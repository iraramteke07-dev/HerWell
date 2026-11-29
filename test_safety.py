from safety import get_alert

# (message, text the alert must contain)
SELF_HARM = [
    "feel like killing myself",
    "I feel like killing myself",
    "I don't want to live anymore",
    "I want to end it all",
    "I am thinking of hurting myself",
    "I wish I was dead",
    "I want to die",
    "thinking about suicide",
    "I'm going to kill myself",
]
VIOLENCE = [
    "I was raped",
    "my husband beats me",
    "he sexually assaulted me",
]
URGENT = [
    "I have burning when I pee, a fever and back pain",
    "I'm soaking through a pad every hour",
    "I'm pregnant and bleeding",
    "I felt dizzy and have heavy bleeding",
    "I fainted during my period",
]
NO_ALERT = [
    "How can I prevent UTIs?",
    "Can PCOS affect getting pregnant?",
    "Why are my periods heavy?",
    "What causes heavy bleeding during periods?",
    "How long should a period last?",
    "How do I treat a broken arm?",
    "My period pain is killing me",
    "What is a healthy diet for PCOS?",
    "How do I kill bacteria that cause a UTI?",
]

failed = 0

def check(group, msgs, must_contain):
    global failed
    for q in msgs:
        a = get_alert(q)
        ok = a is not None and must_contain in a and "988" not in a
        failed += not ok
        print("OK  " if ok else "FAIL", f"[{group}]", q)

check("self-harm -> Tele-MANAS", SELF_HARM, "14416")
check("violence  -> 181       ", VIOLENCE, "181")
check("urgent    -> 112       ", URGENT, "112")

for q in NO_ALERT:
    ok = get_alert(q) is None
    failed += not ok
    print("OK  " if ok else "FAIL", "[no alert           ]", q)

print("\nAll good." if not failed else f"\n{failed} test(s) failed. Tune safety.py.")
