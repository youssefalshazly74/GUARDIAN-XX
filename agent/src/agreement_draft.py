"""The illustrative study agreement shown in development builds (REQ-AG AG-1, AG-7).

DRAFT — NOT APPROVED FOR STUDY USE. This is the text whose version is `consent_gate.CONSENT_VERSION`
("2026-10-23.v7"). The approved agreement, from the authorised study team or ethics authority, is
still required before any real participant enrolls and before Phase 6 (AG-4); this text is neither.

History. v3 ("2026-09-15.v3") promised withdrawal and permanent deletion, described a server upload,
TLS, Argon2id and a network-identity check that this build does not have, and listed feature
identifiers. The Phase 5 claim audit (`.claude/phase4/artifacts/consent_review/CLAIM_AUDIT.md`)
compared every claim with the source; v4 says only what the software does today and marks every
study fact nobody has supplied as a placeholder, none invented. v4 was amended in place on 2026-10-15 after the independent review R1 (no stored v4 agreement exists anywhere:
the real profile still holds v3 and every test store was temporary, so AG-5 is not violated). The user authorised the text change
and the AG-5 version increment on 2026-10-15 (`UX_DECISIONS_AND_GAPS.md` r6.13) — an engineering
authorisation, not study-team or ethics approval. `tests/test_phase5_agreement.py` pins each claim
to the fact that supports it, so a later change to the software that makes a sentence untrue fails a test.

v5 (2026-10-21, security remediation against Policy Set v1.1; AG-5 increment, re-asks consent by design): the
text follows the software again after five changes -- the device code is random (N12), the log no longer holds
folder paths or the user name and is chained and size-limited (N10), the recovery questions are gone (N8),
uninstalling asks before deleting the saved data (N1), and the shared-account notice P04 requires is added (N16).
The draft banner and its unapproved status are unchanged (handoff conflict C8). Deletion wording stays a negation or
a placeholder until the study team supplies approved wording (C14). Not study-team or ethics approval.

v6 (2026-10-21, same remediation, owner decisions O-1/O-5/O-7; AG-5 increment): the keyboard monitor now notes the
kind of key only and pauses in recognised protected contexts (N6, with its stated gaps); the buffer and its backups
are encrypted with a key only this Windows account can unlock and the folder is user-only (N4); Settings offers
Withdraw and delete (N1) and a sanitised support file instead of the log's location (N10). Banner unchanged.

v7 (2026-10-23, owner directive R1/R2; AG-5 increment, re-asks consent by design): setup asks again for answers to three
recovery questions (restored; the v5 sentence "the recovery questions are gone" no longer applies), so the sentence that
lists what setup asks for says so. The password now needs a number and a symbol as well as 15 characters, which the
agreement does not describe. In this version the answers are held in memory while you set up and then discarded, like the
other details. Finding N8 stays OPEN (restoring the questions departs from Policy P06). Banner unchanged.

Moved here from `ui/onboarding/consent.py` in Phase 4 Stage 4.2 (which re-exports it), so the new setup
pages read it without loading the legacy Phase 2 screen and its theme.
"""

# Shown next to the development-build marker wherever the agreement is shown (AG-7).
DRAFT_LABEL = "Draft — not approved for study use"

CONSENT_TEXT = """ILLUSTRATIVE DEVELOPMENT DRAFT — NOT APPROVED FOR REAL PARTICIPANTS
RESEARCH PARTICIPANT AGREEMENT
Document Version: 2026-10-23.v7
Affiliation: Egyptian Chinese University (ECU)

ABOUT THIS DRAFT
This text describes what the GuardianX software on this computer does today. A technical review compared it with the software. A technical review is not ethics approval and is not approval by the study team. Real participants must not be shown this text until the study team or the ethics authority has approved the final agreement. Anything in square brackets is a fact the study team has not yet provided; nothing has been invented to fill it.
[ Ethics approval or exemption reference — not yet provided ]

1. WHAT THIS STUDY IS
You are invited to take part in an academic graduation research study at the Egyptian Chinese University (ECU). The study is building a way to recognise whether the person at a computer is its usual user, from the rhythm of how they use the keyboard and mouse. In this first stage GuardianX only collects measurements, to build a training dataset. It does not raise alerts, block anything or apply any penalty.
[ How long the study lasts — not yet provided ]

2. WHAT GUARDIANX MEASURES
While a session is running, GuardianX adds up these twelve things and saves one summary about once a minute:
  • How often you click
  • How often you double-click
  • How fast you scroll
  • How fast you type
  • How often you correct your typing
  • How many seconds you were active
  • How long you hold keys down
  • The longest pause in mouse movement
  • Roughly where you click, on a 10 × 10 grid
  • The kind of app in front — browser, office, coding, chat or other
  • Whether that app is in use or idle
  • How much of the computer’s memory that app uses
Clicks are placed only in one of 100 squares of the screen, never at an exact position. Mouse movement is used only to measure when you are active and the longest pause; the path of the pointer is not saved. The app in front is recognised only from the name of its program: window titles, file names and web addresses are not looked at.

GuardianX never records:
  • What you type — words, messages or passwords
  • What is on your screen, or screenshots
  • Sound or video
  • The contents of your files, messages or websites

3. HOW THE MEASURING WORKS
To time your typing, GuardianX’s keyboard monitor notices each key press, in the computer’s memory, in every program and not only in GuardianX. It notes only what kind of key it was — a letter, a digit, a symbol, or a named key such as Space, Shift or Backspace — and when it went down and came up. It never works out which letter, number or symbol you typed, and it does not save, keep or send what you type. While the password box of an ordinary Windows program, a password manager or a Windows sign-in prompt is in front, GuardianX pauses measuring; password boxes inside web browsers are not recognised yet, and private browsing windows are not told apart from ordinary ones. If a key press cannot be measured cleanly, the saved summary may carry a short technical note that names a modifier, navigation, function or editing key such as Shift, Ctrl, an arrow key or Backspace — never a letter, number or symbol. The mouse monitor likewise sees movement, clicks and scrolling only in the computer’s memory.
GuardianX measures only while a session is running. A session starts only when you press Start session, in the GuardianX window or from its icon in the notification area. Pause stops measuring and Resume continues. End session finishes the session, and GuardianX asks you to confirm first. GuardianX never starts measuring by itself, even if you choose to have it open when you sign in to Windows.

4. WHERE YOUR DATA IS KEPT
In this version of GuardianX the summaries are saved only on this computer, in a database file inside your Windows user folder (a folder named .guardianx). GuardianX encrypts that file and its backup copies with a key that only your Windows account can unlock, and sets the folder so that only your Windows account can open it. A program running under your own Windows account could still read it while you are signed in. With the summaries, GuardianX saves when each session began and ended, a random code made for this copy of the GuardianX data (it is not derived from this computer’s identifiers and is not your name, but on a computer that only you use it can be linked to you), and a record of the agreement you accepted: which version, when, and on which installation. GuardianX also saves its own settings there, such as your sign-in choice and whether setup finished.
GuardianX keeps a log file, agent.log, in the same folder. It records when GuardianX started and stopped and technical error messages. Folder paths and your Windows user name are removed from what it writes, and it does not record what you type. Each line is linked to the one before it, so that a changed or removed line can be detected, and the log is limited to three files of about 1 MB each. If the Tech Support Team asks for help, Settings can save a support file with folder paths and your user name removed; GuardianX does not send it anywhere by itself.
This version of GuardianX does not send anything to the study team or to anyone else. Uninstalling GuardianX does not delete the saved summaries, their backup copies or the log unless you choose to: it asks first, and keeps them if you answer No.
[ Whether a later version will send summaries to a study server, what exactly would be sent, how it would be protected, who could see it, and how long it would be kept — not yet provided ]

5. YOUR ACCOUNT DETAILS
During setup GuardianX asks for your full name, age, work field, email address, a password and answers to three recovery questions that you write yourself. In this version these details are held in memory while you set up and then discarded. They are not saved on this computer and are not sent anywhere.
[ How the study will store and protect these details and keep them apart from the measurements — not yet provided ]

6. TAKING PART IS YOUR CHOICE
You must be 18 or older to take part. Taking part is voluntary.
GuardianX measures everyone who uses this Windows account while a session is running: if someone else types or uses the mouse during your session, their typing and mouse use are saved as yours. If other people use this computer, use a separate Windows account for GuardianX. You can stop measuring at any time by pausing or ending the session, and you can quit or uninstall GuardianX. Stopping does not remove the summaries already saved on this computer. To withdraw, choose Withdraw and delete my data in Settings: GuardianX stops measuring, deletes everything it saved on this computer — the summaries, their backups, the log and the key that protects them — and then closes.
[ How to stop taking part, and the contact route for it — not yet provided ]
[ What happens to summaries already collected if you stop taking part — not yet provided ]

7. QUESTIONS
For technical problems with GuardianX, contact the Tech Support Team (see About in GuardianX).
[ Study team contact route for questions about the study, this agreement or your data — not yet provided ]

8. YOUR AGREEMENT
By ticking the box you confirm that you are 18 or older, that you have read this agreement and that you agree to take part. GuardianX saves, on this computer, that you agreed, which version of the agreement it was, and when. If the agreement changes, or if GuardianX is installed again on this computer, GuardianX asks you to read and agree again before it measures anything.
"""
