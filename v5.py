import pandas as pd
import re
from datetime import datetime


# --------------------------------------------------
# CONFIG
# --------------------------------------------------

DATASET_FILE = "mailist_5.csv"
MY_EMAIL = "madhavrunnit5@gmail.com"
MY_NAME = "madhav"

AUTOMATED_KEYWORDS = [
    "noreply", "no-reply", "donotreply", "do-not-reply",
    "mailer-daemon", "postmaster", "notifications", "newsletter",
    "digest", "bounce", "auto-confirm", "autoconfirm", "no_reply"
]

ACTION_KEYWORDS = [
    "verify", "validate", "confirm", "acknowledge", "approve",
    "submit", "provide", "share", "send", "review", "check",
    "complete", "fill", "sign", "authorize", "respond",
    "reply", "update", "upload", "download", "click",
    "schedule", "join", "attend", "rsvp",
    "let", "please", "kindly", "could", "can", "would", "will"
]

NOTIFICATION_KEYWORDS = [
    "booked", "activated", "updated", "successful", "invoice",
    "receipt", "result", "confirmed", "confirmation", "shipped",
    "delivered", "processed", "completed", "generated", "received",
    "notification", "statement", "summary", "report", "alert",
    "subscribed", "unsubscribed", "reset", "changed", "signed",
    "registered", "welcome", "thank", "thanks", "congratulations"
]


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

def tokenize(text: str) -> list:
    return re.findall(r'\b\w+\b', str(text).lower())


def is_automated_sender(sender: str) -> bool:
    sender = str(sender).lower()
    local = sender.split("@")[0] if "@" in sender else sender
    return any(kw == local for kw in AUTOMATED_KEYWORDS)


def action_score(text: str) -> int:
    words = tokenize(text)
    return sum(1 for kw in ACTION_KEYWORDS if kw in words)


def notification_score(text: str) -> int:
    words = tokenize(text)
    return sum(1 for kw in NOTIFICATION_KEYWORDS if kw in words)


def has_question(text: str) -> bool:
    return "?" in str(text)


def is_direct_address(text: str, name: str = MY_NAME) -> bool:
    return name.lower() in str(text).lower()


def has_deadline_signal(text: str) -> bool:
    deadline_patterns = [
        r'\bby\s+(today|tomorrow|monday|tuesday|wednesday|thursday|friday)\b',
        r'\bdue\s+(today|tomorrow|this week|next week)\b',
        r'\bdeadline\b',
        r'\burgent\b',
        r'\basap\b',
        r'\bimmediately\b',
        r'\bno later than\b',
        r'\bby eod\b',
        r'\bby end of\b',
    ]
    text_lower = str(text).lower()
    return any(re.search(p, text_lower) for p in deadline_patterns)


def count_recipients(recipient_field: str) -> int:
    """Count number of To: recipients from pipe-separated list."""
    if pd.isna(recipient_field) or str(recipient_field).strip() == "":
        return 0
    return len([r for r in str(recipient_field).split("|") if r.strip()])


def is_bulk_email(recipient_count: int, has_unsubscribe: bool) -> bool:
    if has_unsubscribe:
        return True          # unsubscribe header = definitely bulk
    if recipient_count > 15:
        return True          # genuinely mass-sent
    return False


# --------------------------------------------------
# CLASSIFICATION
# --------------------------------------------------

def classify(row) -> dict:
    subject         = str(row.get("subject", ""))
    sender          = str(row.get("sender", ""))
    snippet         = str(row.get("snippet", ""))
    labels          = str(row.get("labels", ""))
    has_unsubscribe = bool(row.get("has_list_unsubscribe", False))
    recipient_field = str(row.get("to", ""))
    recipient_count = count_recipients(recipient_field)

    combined = f"{subject} {snippet}"

    # --- STAGE 1: GATES ---
    gate_killed_by = None

    if MY_EMAIL.lower() in sender.lower():
        gate_killed_by = "GATE1: Sent by me"
    elif "CATEGORY_PROMOTIONS" in labels:
        gate_killed_by = "GATE2: Promotions label"
    elif "CATEGORY_SOCIAL" in labels:
        gate_killed_by = "GATE3: Social label"
    elif is_automated_sender(sender):
        gate_killed_by = "GATE4: Automated sender"
    elif is_bulk_email(recipient_count, has_unsubscribe):
        gate_killed_by = "GATE5: Bulk/unsubscribe"

    if gate_killed_by:
        return {
            "prediction":     "NO",
            "gate_killed_by": gate_killed_by,
            "a_score": 0, "n_score": 0, "q_flag": False,
            "direct": False, "deadline": False,
            "positive": 0, "negative": 0, "vote_reason": None
        }

    # --- STAGE 2: VOTING ---
    a_score  = action_score(combined)
    q_flag   = has_question(combined)
    direct   = is_direct_address(combined)
    deadline = has_deadline_signal(combined)

    positive = (
        a_score
        + (2 if q_flag   else 0)
        + (1 if direct   else 0)
        + (2 if deadline else 0)
    )

    n_score  = notification_score(combined)
    negative = n_score

    if positive > 0 and positive > negative:
        vote        = "YES"
        vote_reason = f"Passed (positive={positive} > negative={negative})"
    else:
        vote        = "NO"
        vote_reason = f"Failed (positive={positive}, negative={negative})"

    return {
        "prediction":     vote,
        "gate_killed_by": None,
        "a_score":  a_score,  "n_score": n_score,
        "q_flag":   q_flag,   "direct":  direct,
        "deadline": deadline, "positive": positive,
        "negative": negative, "vote_reason": vote_reason
    }


# --------------------------------------------------
# RANKING
# --------------------------------------------------

def compute_age_hours(received_time_str: str) -> float:
    try:
        s = str(received_time_str).strip()
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(s, fmt)
                return (datetime.now() - dt).total_seconds() / 3600
            except ValueError:
                continue
        return 0.0
    except Exception:
        return 0.0


def rank_score(row, result: dict):
    score   = 0
    reasons = []
    combined = f"{row.get('subject', '')} {row.get('snippet', '')}"

    # TIER 1: Urgency
    if result["deadline"]:
        score += 50; reasons.append("deadline(+50)")

    age = compute_age_hours(row.get("received_time", ""))
    if   age > 72: score += 40; reasons.append("age>72h(+40)")
    elif age > 48: score += 30; reasons.append("age>48h(+30)")
    elif age > 24: score += 20; reasons.append("age>24h(+20)")
    elif age > 6:  score += 10; reasons.append("age>6h(+10)")
    else:          score += 5;  reasons.append("age<6h(+5)")

    q = combined.count("?")
    if   q >= 3: score += 15; reasons.append(f"questions={q}(+15)")
    elif q == 2: score += 10; reasons.append(f"questions={q}(+10)")
    elif q == 1: score += 5;  reasons.append(f"questions={q}(+5)")

    # TIER 2: Vote confidence
    vote_bonus = min(result.get("positive", 0) * 4, 30)
    score += vote_bonus; reasons.append(f"vote_confidence(+{vote_bonus})")

    if result["direct"]:
        score += 8; reasons.append("direct_address(+8)")

    # TIER 3: Context
    try:
        tl = int(row.get("thread_length", 1))
    except (ValueError, TypeError):
        tl = 1

    if   tl >= 5: score += 15; reasons.append(f"thread_len={tl}(+15)")
    elif tl >= 3: score += 10; reasons.append(f"thread_len={tl}(+10)")
    elif tl >= 2: score += 5;  reasons.append(f"thread_len={tl}(+5)")

    if bool(row.get("has_attachment", False)):
        score += 5; reasons.append("has_attachment(+5)")

    if "IMPORTANT" in str(row.get("labels", "")) or "STARRED" in str(row.get("labels", "")):
        score += 10; reasons.append("starred/important(+10)")

    return score, " | ".join(reasons)


# --------------------------------------------------
# LOAD DATASET
# --------------------------------------------------

df = pd.read_csv(DATASET_FILE)
print(f"Loaded {len(df)} emails\n")


# --------------------------------------------------
# RUN CLASSIFICATION + RANKING
# --------------------------------------------------

total = correct = mistakes = survivors = 0
gate_kills      = {f"GATE{i}": 0 for i in range(1, 6)}
false_positives = []
false_negatives = []
yes_emails      = []

for _, row in df.iterrows():
    expected   = str(row.get("expected_result", "NO")).strip().upper()
    result     = classify(row)
    prediction = result["prediction"]
    total += 1

    if prediction == "YES":
        survivors += 1
        r_score, r_reason = rank_score(row, result)
        yes_emails.append({
            "subject":       row.get("subject", ""),
            "sender":        row.get("sender", ""),
            "received_time": row.get("received_time", "N/A"),
            "thread_length": row.get("thread_length", 1),
            "deadline":      result["deadline"],
            "direct":        result["direct"],
            "positive":      result["positive"],
            "vote_reason":   result["vote_reason"],
            "rank_score":    r_score,
            "rank_reason":   r_reason,
        })

    if result["gate_killed_by"]:
        gate_num = result["gate_killed_by"].split(":")[0]
        if gate_num in gate_kills:
            gate_kills[gate_num] += 1

    if prediction == expected:
        correct += 1
    else:
        mistakes += 1
        subject  = str(row.get("subject", ""))
        snippet  = str(row.get("snippet", ""))
        category = str(row.get("category", ""))

        entry = {
            "subject": subject, "category": category,
            "expected": expected, "predicted": prediction,
            "gate_killed_by": result["gate_killed_by"],
            "a_score": result["a_score"], "n_score": result["n_score"],
            "q_flag": result["q_flag"], "direct": result["direct"],
            "deadline": result["deadline"], "positive": result["positive"],
            "negative": result["negative"], "vote_reason": result["vote_reason"],
            "snippet": snippet[:200]
        }

        if expected == "YES" and prediction == "NO":
            false_negatives.append(entry)
        elif expected == "NO" and prediction == "YES":
            false_positives.append(entry)

        print("=" * 80)
        print(f"MISCLASSIFIED  [{expected} -> predicted {prediction}]")
        print("=" * 80)
        print(f"  Subject   : {subject}")
        print(f"  Category  : {category}")
        if result["gate_killed_by"]:
            print(f"  Killed by : {result['gate_killed_by']}")
        else:
            print(f"  Vote      : {result['vote_reason']}")
            print(f"  Signals   -> a_score={result['a_score']}  n_score={result['n_score']}  "
                  f"q={result['q_flag']}  direct={result['direct']}  deadline={result['deadline']}")
        print(f"  Snippet   : {snippet[:200]}")
        print()


# --------------------------------------------------
# RESULTS SUMMARY
# --------------------------------------------------

accuracy = (correct / total) * 100
print("=" * 80)
print("RESULTS SUMMARY")
print("=" * 80)
print(f"  Total Emails         : {total}")
print(f"  Survivors (YES)      : {survivors}")
print(f"  Correct Predictions  : {correct}")
print(f"  Mistakes             : {mistakes}")
print(f"    False Negatives    : {len(false_negatives)}  (missed reply-worthy)")
print(f"    False Positives    : {len(false_positives)}  (wrongly flagged)")
print(f"  Accuracy             : {round(accuracy, 2)}%")
print()
print("Gate kill distribution:")
for gate, count in gate_kills.items():
    print(f"  {gate}: {count} emails killed")
print()
reached = total - sum(gate_kills.values())
print(f"Voting survivors breakdown:")
print(f"  Reached voting stage : {reached}")
print(f"  Passed voting (YES)  : {survivors}")


# --------------------------------------------------
# RANKED PRIORITY VIEW
# --------------------------------------------------

if yes_emails:
    ranked = sorted(yes_emails, key=lambda x: x["rank_score"], reverse=True)
    print()
    print("=" * 80)
    print("NEEDS REPLY -- PRIORITY RANKED VIEW")
    print("=" * 80)
    for i, email in enumerate(ranked, start=1):
        dtag = " [DEADLINE]" if email["deadline"] else ""
        utag = " [DIRECT]"   if email["direct"]   else ""
        print(f"\n  #{i:02d}  [Score: {email['rank_score']:>3}]{dtag}{utag}")
        print(f"       Subject  : {email['subject']}")
        print(f"       From     : {email['sender']}")
        print(f"       Received : {email['received_time']}")
        print(f"       Thread   : {email['thread_length']} message(s)")
        print(f"       Vote     : {email['vote_reason']}")
        print(f"       Rank why : {email['rank_reason']}") 
