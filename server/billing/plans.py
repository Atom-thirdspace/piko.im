PLANS = {
    "monthly": {
        "key": "monthly",
        "name": "Piko Pro",
        "cadence": "per month",
        "price": "$6",
        "price_minor": 600, "currency": "USD",
        "blurb": "One payment for 30 days of Pro. No auto-renewal.",
    },
    "yearly": {
        "key": "yearly",
        "name": "Piko Pro",
        "cadence": "per year",
        "price": "$48",
        "price_minor": 4800, "currency": "USD",
        "blurb": "One payment for a year of Pro. No auto-renewal.",
        "highlight": True,
    },
    "classroom": {
        "key": "classroom",
        "name": "Classroom",
        "cadence": "per seat / year",
        "price": "$18",
        "blurb": "For teachers and bootcamps. One payer, a join code for "
                 "students, and everyone gets Pro.",
        "seats": True,
        "min_seats": 5,
        "max_seats": 500,
        "group": "classroom",
    },
    "student": {
        "key": "student",
        "name": "Piko Pro, student",
        "cadence": "per year",
        "price": "$24",
        "price_minor": 2400, "currency": "USD",
        "blurb": "Half price with a verified academic email. Re-verified "
                 "once a year.",
        "requires": "student",
    },
    "team": {
        "key": "team",
        "name": "Teams",
        "cadence": "per seat / year",
        "price": "$40",
        "blurb": "For companies and bootcamps. Buy seats for a team you "
                 "already run; everyone on it gets Pro.",
        "seats": True,
        "min_seats": 2,
        "max_seats": 50,
        "group": "team",
    },
}

# Paid period each one-time Razorpay plan buys, in days.
PLAN_DAYS = {"monthly": 30, "yearly": 365, "student": 365}

PERKS = [
    "Run your code as much as you like, without the hourly cap",
    "The AI tutor without the hourly cap",
    "Full solutions and editorials on every problem",
    "Priority in the judge queue",
    "Ask the tutor why a failed submission failed",
    "Save your own test cases and run them all at once",
    "Re-read every tutor conversation you have had",
    "Two streak freezes a month instead of one",
]
