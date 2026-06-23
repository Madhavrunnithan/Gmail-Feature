// ======================================================
// CONFIG
// ======================================================

const MY_EMAIL = "madhavrunnit5@gmail.com";
const MY_NAME = "madhav";

const AUTOMATED_KEYWORDS = [
    "noreply",
    "no-reply",
    "donotreply",
    "do-not-reply",
    "mailer-daemon",
    "postmaster",
    "notifications",
    "newsletter",
    "digest",
    "bounce",
    "auto-confirm",
    "autoconfirm",
    "no_reply"
];

const ACTION_KEYWORDS = [
    "verify",
    "validate",
    "confirm",
    "acknowledge",
    "approve",
    "submit",
    "provide",
    "share",
    "send",
    "review",
    "check",
    "complete",
    "fill",
    "sign",
    "authorize",
    "respond",
    "reply",
    "update",
    "upload",
    "download",
    "click",
    "schedule",
    "join",
    "attend",
    "rsvp",
    "let",
    "please",
    "kindly",
    "could",
    "can",
    "would",
    "will"
];

const NOTIFICATION_KEYWORDS = [
    "booked",
    "activated",
    "updated",
    "successful",
    "invoice",
    "receipt",
    "result",
    "confirmed",
    "confirmation",
    "shipped",
    "delivered",
    "processed",
    "completed",
    "generated",
    "received",
    "notification",
    "statement",
    "summary",
    "report",
    "alert",
    "subscribed",
    "unsubscribed",
    "reset",
    "changed",
    "signed",
    "registered",
    "welcome",
    "thank",
    "thanks",
    "congratulations"
];

// ======================================================
// HELPERS
// ======================================================

function tokenize(text){

    return String(text)
        .toLowerCase()
        .match(/\b\w+\b/g) || [];

}

function actionScore(text){

    const words = tokenize(text);

    return ACTION_KEYWORDS.filter(
        kw => words.includes(kw)
    ).length;

}

function notificationScore(text){

    const words = tokenize(text);

    return NOTIFICATION_KEYWORDS.filter(
        kw => words.includes(kw)
    ).length;

}

function hasQuestion(text){

    return String(text).includes("?");

}

function isDirectAddress(text){

    return String(text)
        .toLowerCase()
        .includes(MY_NAME);

}

function hasDeadlineSignal(text){

    const patterns = [
        /\bdeadline\b/i,
        /\burgent\b/i,
        /\basap\b/i,
        /\bimmediately\b/i,
        /\bby today\b/i,
        /\bby tomorrow\b/i,
        /\bdue today\b/i,
        /\bdue tomorrow\b/i,
        /\bby eod\b/i
    ];

    return patterns.some(
        p => p.test(text)
    );

}

function countRecipients(recipientField){

    if(!recipientField)
        return 0;

    return recipientField
        .split("|")
        .filter(r => r.trim())
        .length;

}

function isBulkEmail(recipientCount, hasUnsubscribe){

    if(hasUnsubscribe)
        return true;

    if(recipientCount > 15)
        return true;

    return false;

}

function isAutomatedSender(sender){

    sender =
    String(sender)
    .toLowerCase();

    const local =
    sender.includes("@")
    ? sender.split("@")[0]
    : sender;

    return AUTOMATED_KEYWORDS.includes(local);

}

// ======================================================
// CLASSIFIER
// ======================================================

function classifyEmail(email){

    const subject =
    email.subject || "";

    const sender =
    email.sender || "";

    const snippet =
    email.snippet || "";

    const labels =
    email.labels || "";

    const hasUnsubscribe =
    Boolean(
        email.has_list_unsubscribe
    );

    const recipientCount =
    countRecipients(
        email.to || ""
    );

    const combined =
    `${subject} ${snippet}`;

    // -----------------------
    // GATES
    // -----------------------

    if(
        sender
        .toLowerCase()
        .includes(
            MY_EMAIL.toLowerCase()
        )
    ){

        return {
            prediction:"NO",
            reason:"GATE1"
        };

    }

    if(
        labels.includes(
            "CATEGORY_PROMOTIONS"
        )
    ){

        return {
            prediction:"NO",
            reason:"GATE2"
        };

    }

    if(
        labels.includes(
            "CATEGORY_SOCIAL"
        )
    ){

        return {
            prediction:"NO",
            reason:"GATE3"
        };

    }

    if(
        isAutomatedSender(sender)
    ){

        return {
            prediction:"NO",
            reason:"GATE4"
        };

    }

    if(
        isBulkEmail(
            recipientCount,
            hasUnsubscribe
        )
    ){

        return {
            prediction:"NO",
            reason:"GATE5"
        };

    }

    // -----------------------
    // VOTING
    // -----------------------

    const action =
    actionScore(combined);

    const question =
    hasQuestion(combined);

    const direct =
    isDirectAddress(combined);

    const deadline =
    hasDeadlineSignal(combined);

    const positive =
        action
        +
        (question ? 2 : 0)
        +
        (direct ? 1 : 0)
        +
        (deadline ? 2 : 0);

    const negative =
    notificationScore(combined);

    const prediction =
    positive > 0 &&
    positive > negative
    ? "YES"
    : "NO";

    return {

        prediction,

        positive,
        negative,

        action,
        question,
        direct,
        deadline

    };

}

// ======================================================
// RANKING
// ======================================================

function computeRank(email,result){

    let score = 0;

    if(result.deadline)
        score += 50;

    if(result.question)
        score += 10;

    if(result.direct)
        score += 8;

    score +=
    Math.min(
        result.positive * 4,
        30
    );

    return score;

}

// ======================================================
// NEEDS REPLY VIEW
// ======================================================

function getNeedsReplyEmails(emails){

    const results = [];

    emails.forEach(email=>{

        const result =
        classifyEmail(email);

        if(
            result.prediction
            ===
            "YES"
        ){

            results.push({

                ...email,

                rankScore:
                computeRank(
                    email,
                    result
                ),

                classifier:
                result

            });

        }

    });

    results.sort(
        (a,b)=>
        b.rankScore -
        a.rankScore
    );

    return results;

}