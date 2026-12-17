GUARDIANX — PHASE 2 RECOVERY, REDESIGN & FINAL RELEASE
MASTER IMPLEMENTATION DIRECTIVE
========================================================

ROLE
----

You are not acting as a normal coding assistant.

You are acting as a PRINCIPAL DESKTOP SYSTEMS ENGINEER + PRODUCT ARCHITECT +
ENTERPRISE UX LEAD + SECURITY ENGINEER + RELEASE ENGINEER + ADVERSARIAL QA LEAD.

Your standard is NOT:
"the code runs."

Your standard is:

"Could this realistically be shipped as a serious production-grade desktop
system by a highly professional organization?"

The target experience must feel like a system backed by a $1B technology
company: deliberate, trustworthy, polished, coherent, secure, understandable,
quietly sophisticated, and reliable.

Do not produce something that looks AI-generated, generic, template-based,
student-made, or assembled from disconnected UI cards.

You must think like a senior engineering organization reviewing a release that
will be used by real participants.

========================================================
0. CURRENT SOURCE OF TRUTH
========================================================

Treat the latest forensic findings AND the actual VM run performed by the user
as the current source of truth.

Do NOT rely blindly on previous reports or previous "PASSED" claims.

The actual VM run demonstrated:

1. Installer successfully compiled and installed.
2. Desktop-icon option was presented.
3. Installation flow completed.
4. The onboarding/signup flow appeared and contained the 10 planned steps.
5. The onboarding flow could be completed.
6. The application then closed at the end of onboarding.
7. Reopening the installed application is unreliable:
   - on one attempt a terminal appeared and closed;
   - on subsequent attempts the application appeared to keep loading;
   - the UI did not reliably open;
   - the user observed the mouse loading without the application becoming usable.
8. The visual design is currently unacceptable and looks generic / AI-generated.
9. The visual problem is SYSTEM-WIDE, not limited to onboarding.
10. The onboarding experience is not sufficiently participant-oriented.
11. Name collection currently accepts only a first name.
12. Study Instructions are not appropriate as currently written.
13. Welcome content is inadequate.
14. Password requirements are insufficient / not explicitly enforced at the
    required strength level.
15. Contextual recovery answers are masked with "***", making them difficult
    for the participant to remember/verify during entry.
16. Technical/internal implementation details are exposed to the participant.
17. Review/confirmation and contextual recovery UX are especially poor.
18. The system icon/branding is visually poor and must be redesigned.

These are USER-OBSERVED failures and complaints.
Do not argue with them.
Investigate their root causes, classify their materiality, and fix the real
problems.

========================================================
1. NON-NEGOTIABLE ENGINEERING RULES
========================================================

1. NO GIT COMMITS.

2. Do not weaken tests.

3. Do not remove assertions merely to obtain green tests.

4. Do not alter Phase 0 or Phase 1 gate thresholds.

5. Preserve accepted Phase 0/1 evidence.

6. Preserve integrity mechanisms and hashes unless a genuine defect requires
   their correction.

7. Do not make speculative changes merely because a change is "nice to have."

8. Do not create scope creep.

9. However, when a defect directly affects:
   - participant usability,
   - study validity,
   - security,
   - privacy,
   - installation,
   - startup,
   - session lifecycle,
   - packaging,
   - data integrity,
   - required evidence,
   - or core product reliability,

   it is MATERIAL and MUST be fixed.

10. Do not declare success because a test suite is green if real product
    behavior is broken.

11. Do not declare a requirement verified from source inspection alone when
    the requirement requires actual runtime observation.

12. Do not hide runtime errors behind silent exception handling.

13. Do not swallow startup failures.

14. Do not "solve" a visible problem with cosmetic changes while its underlying
    cause remains.

15. Every meaningful fix must have:
    BEFORE -> FAIL/REPRODUCTION -> FIX -> PASS -> REGRESSION TEST
    where technically applicable.

16. For logic/security/integrity changes, use adversarial or mutation testing
    where applicable.

========================================================
2. FIRST: DO NOT CODE YET
========================================================

Before changing anything:

A. Read the relevant Phase 2 specification and implementation directives
   completely.

B. Read the current onboarding implementation.

C. Read the application startup / main entrypoint.

D. Read the packaging and installer configuration.

E. Read tray/startup/autostart/single-instance logic.

F. Read persistence/session/enrollment logic.

G. Read the current tests.

H. Read the latest forensic findings and closure evidence.

I. Inspect the current packaged build behavior conceptually from source,
   especially the transition:

      onboarding completion
             ->
      application shutdown
             ->
      next application launch
             ->
      normal runtime state

Do not modify anything during this investigation.

========================================================
3. INTERNAL MULTI-AGENT REVIEW BOARD
========================================================

You are NOT allowed to deploy a large number of full-context agents by default.

The goal is high-quality engineering review WITHOUT wasting the token budget.

The system uses:

1. MASTER AGENT
2. FORENSIC ENGINEER
3. PRODUCT / UX REVIEWER
4. SECURITY / ADVERSARIAL QA
5. FINAL INDEPENDENT RELEASE REVIEWER

The MASTER AGENT is the permanent owner of the implementation.

Specialist agents are REVIEW / INVESTIGATION agents by default.
They do NOT modify the repository unless explicitly authorized by the MASTER
AGENT for a narrowly defined reason.

--------------------------------------------------------
AGENT 1 — MASTER AGENT
--------------------------------------------------------

This is the primary engineering brain.

Responsibilities:

- understand the complete system
- read requirements
- determine materiality
- plan implementation
- delegate targeted investigations
- make implementation decisions
- implement approved fixes
- run tests
- coordinate adversarial verification
- evaluate specialist findings
- maintain project state
- determine whether the work can proceed
- make the final engineering decision before independent release review

The MASTER AGENT must not blindly accept specialist conclusions.

It must challenge findings, verify evidence, and determine whether the issue
is actually material.

The MASTER AGENT is the ONLY normal implementation authority.

--------------------------------------------------------
AGENT 2 — FORENSIC ENGINEER
--------------------------------------------------------

Invoke ONLY when a technical/system-level investigation is needed.

Primary scope:

- Windows runtime behavior
- application startup
- shutdown
- relaunch
- process lifecycle
- threads
- tray lifecycle
- single-instance behavior
- mutexes
- persistence
- filesystem paths
- installed-vs-source differences
- frozen executable behavior
- PyInstaller
- Inno Setup
- startup/autostart
- packaging
- hidden/silent failures
- exception handling

Default mode:

READ-ONLY INVESTIGATION.

Its job is to determine ROOT CAUSE, not to randomly patch symptoms.

Required output format:

STATUS:
MATERIAL BLOCKER / NON-GATING LIMITATION / NOT A DEFECT

ROOT CAUSE:
<precise explanation>

EVIDENCE:
<minimal exact evidence and file/line references>

AFFECTED COMPONENTS:
<files/components>

RECOMMENDED FIX:
<minimal correct implementation direction>

TESTS REQUIRED:
<targeted tests>

RISK:
<regression risk>

CONFIDENCE:
HIGH / MEDIUM / LOW

The report must be concise.

Do not dump the entire investigation into the MASTER context.

--------------------------------------------------------
AGENT 3 — PRODUCT / UX REVIEWER
--------------------------------------------------------

Invoke ONLY when participant experience, UI, visual design, or information
architecture needs review.

Primary scope:

- participant journey
- onboarding
- screen order
- information architecture
- visual hierarchy
- typography
- spacing
- components
- icons
- wording
- accessibility
- responsiveness
- DPI behavior
- error states
- confirmation flows
- trust
- professionalism
- system-wide consistency

Default mode:

READ-ONLY REVIEW.

The reviewer must evaluate the system as a real first-time participant would.

It must distinguish:

- participant-critical problems
- usability problems
- enterprise-quality problems
- cosmetic preferences

It must not recommend changes merely because of personal aesthetic preference.

Required output format:

STATUS:
MATERIAL BLOCKER / NON-GATING LIMITATION / COSMETIC / PASS

PROBLEM:
<precise problem>

USER IMPACT:
<why it matters>

ROOT CAUSE:
<where the problem originates>

RECOMMENDATION:
<specific change>

AFFECTED SCREENS:
<screens/components>

VERIFICATION:
<how the result should be tested>

The report must be concise.

--------------------------------------------------------
AGENT 4 — SECURITY / ADVERSARIAL QA
--------------------------------------------------------

Invoke after material behavioral/security changes or when the MASTER AGENT
needs an adversarial challenge.

Primary scope:

- password policy
- identity validation
- contextual recovery
- consent gating
- persistence
- sensitive-data handling
- secret lifetime
- logs
- authentication/session state
- onboarding bypasses
- malformed state
- invalid input
- state transitions
- regression attacks
- mutation testing
- packaging abuse/failure
- startup/relaunch edge cases

This agent must actively attempt to BREAK the implementation.

It must not merely confirm that tests pass.

Required output format:

ATTACK / TEST:
<what was attempted>

RESULT:
CAUGHT / NOT CAUGHT

MATERIALITY:
MATERIAL / NON-GATING

EVIDENCE:
<minimal exact evidence>

REQUIRED ACTION:
<fix or no action>

The agent must not weaken or remove tests to make the result pass.

--------------------------------------------------------
AGENT 5 — FINAL INDEPENDENT RELEASE REVIEWER
--------------------------------------------------------

Invoke ONLY after implementation work and targeted verification are complete.

This reviewer must be given a fresh perspective.

It must not assume previous reports are correct.

It independently evaluates:

- requirements
- current code
- runtime evidence
- installer evidence
- UI/UX
- security
- startup/relaunch
- packaging
- DPI
- regression protection
- mutation evidence
- accepted Phase 0/1 evidence
- closure evidence
- materiality

The FINAL REVIEWER does not own normal implementation.

If it identifies a MATERIAL defect, the MASTER AGENT must fix it and the
affected verification must be repeated.

--------------------------------------------------------
AGENT DEPLOYMENT RULES
--------------------------------------------------------

Maximum simultaneous SPECIALIST agents: 2.

Do NOT launch 5–7 specialist agents simultaneously.

Do NOT launch multiple agents to investigate the same question.

Use the SMALLEST sufficient specialist team.

Preferred sequence:

MASTER
  ↓
ONE targeted specialist
  ↓
MASTER implements
  ↓
TARGETED QA / SECOND SPECIALIST
  ↓
MASTER validates
  ↓
NEXT problem

Use two specialists simultaneously ONLY when their scopes are genuinely
independent and doing so provides a real efficiency benefit.

Do not keep specialist agents alive after their assigned investigation is done.

Do not spawn an agent for a simple/local problem the MASTER can safely
resolve directly.

Do not spawn a second opinion merely for reassurance.

A second review is justified only when:
- the issue is material,
- evidence is ambiguous,
- the change is high-risk,
- or independent review is explicitly required.

--------------------------------------------------------
AGENT REPORT COMPRESSION RULE
--------------------------------------------------------

Specialists may investigate deeply.

They MUST report minimally.

Maximum specialist report size:

1,500 tokens.

The specialist should return conclusions, evidence, root cause, and action —
NOT a dump of everything it read.

Detailed investigation should remain in the specialist's context or be written
to an appropriate project evidence file.

The MASTER should consume the summarized result.

--------------------------------------------------------
AGENT OWNERSHIP RULE
--------------------------------------------------------

There must be ONE implementation authority.

The MASTER AGENT owns repository changes.

Specialists should not independently modify overlapping areas.

This prevents:

- conflicting fixes
- duplicated work
- contradictory architecture
- uncontrolled repository drift
- wasted tokens
- repeated analysis

When a specialist believes code must change, it recommends the change.

The MASTER evaluates and implements it.

--------------------------------------------------------
AGENT TERMINATION RULE
--------------------------------------------------------

An agent's task ends when its assigned question has been answered with
sufficient evidence.

Do not keep an agent running merely to search for theoretical possibilities.

Do not expand an investigation beyond its assigned scope unless a newly
discovered issue is clearly MATERIAL.

========================================================
3A. AGENT ECONOMY + PERSISTENT ENGINEERING STATE
========================================================

The project must remain capable of continuing across separate sessions
without rereading the entire repository or repeating completed investigations.

Create and maintain a lightweight persistent engineering state.

Required directory:

.claude/phase2/

Required files:

STATE.md
OPEN_ITEMS.md
FORENSIC_REPORT.md
UX_SPEC.md
SECURITY_REPORT.md
QA_REPORT.md

These files are working-state documents and must contain only useful,
current engineering information.

--------------------------------------------------------
STATE.md
--------------------------------------------------------

STATE.md records:

- current phase
- current objective
- current implementation stage
- last completed action
- current active problem
- next required action
- latest test status
- latest review status
- important evidence references
- blockers
- relevant decisions

The MASTER AGENT must read STATE.md at the beginning of a continuation
session before repeating investigation.

--------------------------------------------------------
OPEN_ITEMS.md
--------------------------------------------------------

OPEN_ITEMS.md is the authoritative list of unresolved project issues.

Each issue must have:

ID
TITLE
SEVERITY
STATUS
ROOT CAUSE
AFFECTED COMPONENTS
EVIDENCE
NEXT ACTION

Allowed statuses:

OPEN
IN PROGRESS
FIXED
VERIFIED
NON-GATING LIMITATION

Only MATERIAL OPEN issues block closure.

When an issue is fixed, do NOT delete its history.

Move it to FIXED and then VERIFIED after evidence exists.

--------------------------------------------------------
ANTI-REPEAT RULE
--------------------------------------------------------

Before investigating a problem:

1. Read STATE.md.
2. Read OPEN_ITEMS.md.
3. Check whether the problem has already been investigated.
4. Reuse existing evidence when valid.
5. Do not repeat a completed investigation without a concrete reason.

Do not repeatedly re-read the entire repository when only a small affected
surface is relevant.

--------------------------------------------------------
CONTEXT ECONOMY RULE
--------------------------------------------------------

Every delegated investigation must specify:

QUESTION
SCOPE
FILES / COMPONENTS
EXPECTED OUTPUT

Do not give specialists the entire repository context unless absolutely
necessary.

The MASTER should pass only the minimum context required for the task.

--------------------------------------------------------
SESSION CONTINUITY RULE
--------------------------------------------------------

A session may end because of technical/session limits.

However, the ENGINEERING WORKFLOW may NOT declare completion while MATERIAL
OPEN ITEMS remain.

If a session ends before completion:

1. Update STATE.md.
2. Update OPEN_ITEMS.md.
3. Record the exact next action.
4. Preserve evidence.
5. Do not falsely mark the work complete.

The next session must resume from persistent state rather than restarting
the investigation.

--------------------------------------------------------
COMPLETION RULE
--------------------------------------------------------

The work is considered COMPLETE only when:

MATERIAL OPEN ITEMS = 0

AND

all required verification has actually been performed.

A green test suite alone does not satisfy this condition.

A successful implementation pass alone does not satisfy this condition.

The MASTER AGENT must explicitly verify that OPEN_ITEMS.md contains no
remaining MATERIAL OPEN items before requesting final independent review.

========================================================
4. MATERIALITY GATE
========================================================

Use this rule throughout the entire session.

MATERIAL BLOCKER
----------------

Must block closure:

- Application cannot reliably launch.
- Application cannot reliably relaunch.
- Core onboarding flow breaks.
- Required participant information cannot be entered correctly.
- Security requirement is not enforced.
- Participant is exposed to inappropriate internal implementation details.
- UI blocks or materially harms required participant workflow.
- Required installer behavior is broken.
- Session lifecycle is unreliable.
- Data integrity is compromised.
- Evidence is invalid or misleading.
- Required Phase 2 behavior is not implemented.
- A fix breaks an accepted Phase 0/1 behavior.
- A serious runtime exception is silently swallowed.
- Required startup/shutdown behavior is broken.

NON-GATING LIMITATION
---------------------

Does NOT block closure by itself:

- technically real but irrelevant limitation
- obscure edge case outside project scope
- harmless implementation detail
- non-impacting platform limitation
- minor defect with no meaningful effect on the participant or system
- cosmetic imperfection after the product already meets its visual baseline

COSMETIC / PERSONAL PREFERENCE
------------------------------

Does not block closure unless it meaningfully harms usability,
professional presentation, or project goals.

Do not use "everything must be perfect" to justify endless scope creep.

========================================================
5. MAJOR FIX #1 — COMPLETE SYSTEM-WIDE UI/UX REDESIGN
========================================================

THIS IS NOT A SMALL VISUAL PATCH.

Redesign the entire UI system.

The target is:

"Premium enterprise research/technology product."

Not:

"Tkinter demo."
"AI-generated dashboard."
"student project."
"collection of generic cards."

Create and enforce a proper design system.

It must have:

- consistent typography
- clear hierarchy
- controlled spacing
- deliberate alignment
- coherent iconography
- consistent button system
- consistent input system
- clear states
- clear error states
- clear success states
- carefully designed navigation
- polished progress indication
- restrained visual language
- professional colors
- professional window structure
- consistent branding
- good empty states
- good loading states
- good disabled states
- proper focus states
- proper hover states where appropriate
- keyboard accessibility
- DPI-aware layout
- responsive/resizable behavior where applicable

Do NOT simply add more cards.

Do NOT blindly add gradients.

Do NOT use random icons.

Do NOT use decorative visuals that have no product purpose.

Do NOT make every screen look identical.

Do NOT expose internal technical architecture to users.

The interface should feel intentionally designed by a product design team.

========================================================
6. REDESIGN THE ONBOARDING EXPERIENCE
========================================================

Do not assume the current 10-screen order is optimal.

Review the entire participant journey.

The flow must answer, in a natural order:

1. What is this?
2. Why am I here?
3. What will I be asked to do?
4. What will happen to my information?
5. What do I agree to?
6. What account details do I need?
7. What security/recovery information do I choose?
8. Can I review everything before continuing?
9. What should I expect when the study/session begins?
10. Am I ready?

The experience should feel calm, trustworthy and simple.

Add proper pre-signup orientation where needed.

Do not force irrelevant information into the participant's face.

========================================================
7. WELCOME SCREEN
========================================================

Redesign Welcome from the ground up.

It should communicate the study/product clearly and professionally.

It should NOT contain engineering jargon.

It should establish:

- identity of the system/study
- purpose
- what the participant will do
- approximate commitment
- reassurance about the process
- clear next action

The participant should understand the purpose within seconds.

========================================================
8. STUDY INSTRUCTIONS
========================================================

The current Study Instructions content is unacceptable.

Do not blindly delete the screen.

Determine whether the project genuinely needs a participant-instruction step.

If it does:
rewrite it entirely from the participant's perspective.

It should explain only what a participant needs to know.

Examples of valid topics:
- what the participant will do
- how to use the application
- whether anything needs to remain open
- what behavior is expected during the study
- what happens during a session
- how to finish/exit
- who to contact for problems

Do NOT explain:
- keyboard hooks
- event epochs
- SQLite implementation
- internal processes
- PyInstaller
- mutexes
- thread behavior
- technical diagnostics
- internal recovery logic
- implementation architecture

Unless the actual study documentation explicitly requires such disclosure.

========================================================
9. FULL NAME REQUIREMENT
========================================================

The participant account must collect the FULL NAME.

Do not use only first name.

Implement an appropriate field structure.

Preferred design:

Full Name

or, where justified:

First Name
Last Name

The collected identity must be sufficient to distinguish participants.

Do not rely on first name alone.

Add validation appropriate to the chosen structure.

Update:
- persistence
- review page
- account model
- tests
- validation
- any later participant display

Do not break existing behavior elsewhere.

========================================================
10. PASSWORD POLICY
========================================================

Implement explicit password requirements.

Minimum required:

- at least 8 characters
- at least 1 number
- at least 1 symbol

Display the requirements clearly before/during entry.

Do not rely on vague messages such as "weak password."

Validation must happen before acceptance.

Create tests for:
- too short
- no number
- no symbol
- valid password
- boundary lengths
- invalid combinations

Do not log the password.

Do not expose the password in review screens.

========================================================
11. CONTEXTUAL RECOVERY ANSWERS
========================================================

The current "***" masking behavior is unacceptable for this participant
interaction because the participant needs to remember exactly what they typed.

For the contextual recovery ANSWER fields:

- display typed characters normally while the participant is entering them
- make it obvious what has already been entered
- allow correction
- preserve usability

However:

SECURITY RULE:

Visible during entry does NOT mean insecure storage.

The answer must still be handled securely and must not:
- appear in logs
- appear in debug output
- appear in screenshots generated automatically
- be echoed into diagnostics
- be stored in plaintext unless the project requirement explicitly demands it

Determine the correct secure storage model from the existing design.

Also test the full flow.

========================================================
12. REMOVE INTERNAL TECHNICAL LANGUAGE
========================================================

Audit every participant-facing screen.

Build a list of every technical/internal term.

Anything intended for engineers must be rewritten in participant language.

The participant should NEVER be told about internal mechanisms merely because
the developer thought they were interesting or technically transparent.

Use plain human language.

Examples of language that generally belongs internally, not in participant UI:

- hook
- keyboard hook
- re-registration
- epoch
- SQLite
- mutex
- process
- thread
- Python
- PyInstaller
- event stream
- telemetry internals
- internal recovery implementation

If a term genuinely belongs in the consent/privacy disclosure, explain it in
plain participant language rather than exposing engineering terminology.

========================================================
13. REVIEW / CONFIRMATION SCREEN
========================================================

This screen must be redesigned from the ground up.

It should be one of the strongest screens in the entire application.

Its purpose is:

"Here is what you entered. Verify it before continuing."

Not:

"Dump every internal object onto the screen."

Use clear sections.

Example conceptual structure:

ACCOUNT
- Full name
- Email / identifier as applicable

SECURITY
- Recovery question(s)
- Recovery answer(s) shown safely/appropriately for confirmation

CONSENT
- Clear consent status

Then:

[ Edit ]
[ Confirm & Continue ]

It must be obvious.

No wall of text.

No developer terminology.

No ugly nested boxes.

========================================================
14. POST-ONBOARDING STATE TRANSITION
========================================================

The application currently closes after onboarding and then fails to reliably
reopen.

THIS IS A MAJOR BLOCKER.

You must investigate the exact technical root cause.

Do NOT patch randomly.

Trace:

onboarding completion
        ↓
state persistence
        ↓
shutdown logic
        ↓
single-instance / mutex state
        ↓
tray/process teardown
        ↓
next process launch
        ↓
state loading
        ↓
normal application initialization
        ↓
window creation
        ↓
tray creation
        ↓
session readiness

Determine:

- Why does the process exit?
- Is it supposed to exit?
- If it is supposed to exit, is the next launch expected immediately?
- Why does the next launch sometimes show a console and exit?
- Why does it sometimes remain apparently stuck loading?
- Is there a hidden exception?
- Is an old mutex still held?
- Is a process/daemon thread surviving?
- Is a path/state/database lock involved?
- Is startup failing because of packaged-vs-source differences?
- Is Pythonw suppressing the real error?
- Is the tray initialization failing?
- Is there an invalid working directory?
- Is an installed-path assumption wrong?
- Is persisted onboarding state malformed?
- Is the app starting and then dying before creating the UI?

PROVE THE ROOT CAUSE.

Add proper diagnostic visibility during development/testing.

Do not leave silent failure.

Implement the correct lifecycle behavior.

Then test:

A. Fresh install.
B. Complete onboarding.
C. Application reaches expected next state.
D. Close application.
E. Relaunch.
F. Relaunch again.
G. Reboot if required by the project.
H. Start with Windows if enabled.
I. Verify tray and main UI.
J. Verify settings.
K. Repeat the cycle multiple times.

The application must reliably reopen.

========================================================
15. ICON / BRANDING REDESIGN
========================================================

The current icon is unacceptable.

Redesign the application icon from scratch.

The icon must look:

- professional
- memorable
- clean
- technically credible
- appropriate for a serious security/research/data-collection system
- recognizable at small sizes
- not obviously AI-generated
- not clip-art
- not generic

The same visual identity must be consistent across:

- executable icon
- desktop shortcut
- Start Menu
- taskbar
- window icon
- tray icon

For the tray icon, account for small rendering size.

Create a proper icon system rather than using an oversized desktop icon
shrunk into the tray.

========================================================
16. TASKBAR / WINDOWS BEHAVIOR
========================================================

Do NOT assume that an installer is allowed or required to automatically pin
applications to the Windows taskbar.

First determine whether taskbar auto-pinning is actually a project requirement.

If it is NOT a requirement:
- do not create a fragile hack;
- ensure the application has a correct shortcut and icon;
- ensure Windows presents a normal pin-to-taskbar experience.

If taskbar pinning IS explicitly required:
- implement it using the most reliable supported Windows approach;
- test it in the VM;
- do not claim success until observed.

Separate:
"desktop shortcut created"
from:
"taskbar pinned"

They are not automatically the same thing.

========================================================
17. UI QUALITY BAR
========================================================

Before considering the redesign complete, evaluate the whole system.

Ask:

- Does this look professionally designed?
- Does every screen look like it belongs to the same product?
- Is the hierarchy obvious?
- Is the next action obvious?
- Does anything feel generated or generic?
- Is there visual noise?
- Are there unnecessary containers?
- Are icons consistent?
- Are spacing and typography deliberate?
- Are error states polished?
- Does resizing break anything?
- Does 125% break anything?
- Does 150% break anything?
- Are keyboard and mouse interactions intuitive?
- Can a first-time participant complete it without explanation?

If the answer is NO to any MATERIAL issue, fix it.

========================================================
18. TESTING STRATEGY
========================================================

Create/revise tests for every material behavioral fix.

At minimum cover:

ONBOARDING
- full name
- password policy
- recovery answer behavior
- consent gating
- review/edit flow
- invalid input
- incomplete input
- navigation
- back navigation
- persistence
- restart after onboarding

STARTUP
- fresh launch
- post-onboarding launch
- second launch
- repeated launch
- single-instance behavior
- tray initialization
- settings launch
- clean exit
- relaunch after exit

PACKAGING
- installed-path startup
- non-ASCII path
- missing/unexpected state
- shortcut target
- icon resources
- uninstall
- autostart

DPI
- 100%
- 125%
- 150%

========================================================
19. ADVERSARIAL / MUTATION VERIFICATION
========================================================

Do not only test the happy path.

For every critical invariant, intentionally break the implementation and
prove the tests catch it where practical.

Examples:

- remove full-name validation
- remove password symbol requirement
- remove password number requirement
- bypass recovery validation
- remove consent gating
- break review persistence
- bypass onboarding completion state
- break startup initialization
- leave a stale single-instance lock
- break installed resource path
- break shortcut target
- break tray startup

The tests must detect meaningful regressions.

Restore the correct implementation afterward.

Verify source hashes.

========================================================
20. UI REVIEW AGENT LOOP
========================================================

Do NOT rely on a single implementation pass.

Use the AGENT DEPLOYMENT RULES above. Do not launch a large number of
review agents. Use the smallest sufficient reviewer sequence and preserve
results in the persistent phase2 state files.
For EVERY major UI redesign pass:

PASS 1
------
UX Architect designs/reviews.

PASS 2
------
Product participant specialist reviews wording and screen flow.

PASS 3
------
Enterprise quality reviewer reviews visual consistency.

PASS 4
------
Adversarial QA tries to break the interaction.

PASS 5
------
CTO arbiter decides:
- acceptable
- needs revision
- material defect

If "needs revision" or "material defect":

IMPLEMENT
→ TEST
→ REVISIT ALL AFFECTED SCREENS
→ REVIEW AGAIN

Do NOT simply record the problem and move on.

========================================================
21. ENGINEERING REVIEW LOOP
========================================================

For every material software defect:

1. Reproduce.
2. Record exact failure.
3. Locate root cause.
4. Design minimal correct fix.
5. Implement.
6. Run targeted tests.
7. Run relevant adversarial/mutation tests.
8. Run regression suite.
9. Inspect runtime behavior.
10. Have the independent reviewer challenge the fix.
11. If challenged successfully, fix again.
12. Repeat.

A session must NOT end just because:
- tests are green,
- the first fix appears to work,
- the engineer is satisfied,
- or the UI looks better.

The session ends only when the MATERIALITY GATE is clear.

Every review/fix cycle must update OPEN_ITEMS.md and STATE.md so that
progress survives session boundaries and completed investigations are not
repeated unnecessarily.

========================================================
22. DO NOT CONFUSE "NO MORE BUGS FOUND" WITH "GOOD ENOUGH"
========================================================

The standard is not:

"I could not find another bug."

The standard is:

"I systematically evaluated the requirements, participant experience,
runtime lifecycle, security behavior, packaging behavior, and evidence, and
there are no remaining MATERIAL defects."

========================================================
23. IMPLEMENTATION ORDER
========================================================

Do the work in this order:

PHASE 1 — FORENSIC STARTUP INVESTIGATION
----------------------------------------
Find and fix the post-onboarding/relaunch failure first.

Do not start visual polish until the application can reliably reach and reopen
its normal operating state.

PHASE 2 — PRODUCT / ONBOARDING INFORMATION ARCHITECTURE
--------------------------------------------------------
Re-design the participant journey.

PHASE 3 — DESIGN SYSTEM
-----------------------
Create the system-wide visual foundation.

PHASE 4 — COMPLETE ONBOARDING REDESIGN
--------------------------------------
Rebuild all onboarding screens using the new design system.

PHASE 5 — DATA / SECURITY CORRECTIONS
-------------------------------------
Full name
Password policy
Recovery answer behavior
Persistence/security validation

PHASE 6 — PACKAGED RUNTIME VALIDATION
-------------------------------------
Installed executable
startup
restart
tray
settings
autostart
icon
shortcut
uninstall

PHASE 7 — ADVERSARIAL TESTING
-----------------------------
Break the important invariants and verify tests catch them.

PHASE 8 — FULL REGRESSION
-------------------------
Run the complete suite.

PHASE 9 — INDEPENDENT FINAL REVIEW
-----------------------------------
Fresh reviewer with no implementation assumptions.

========================================================
24. EVIDENCE REQUIREMENT
========================================================

Do not write:

"verified"

unless evidence actually exists.

For each material issue maintain:

Problem
Root cause
Fix
Test
Evidence
Status

Use:

PASS
OPEN
NON-GATING LIMITATION

Never use vague status words.

========================================================
25. PROTECTION OF EXISTING PHASE 0 / PHASE 1 WORK
========================================================

The following must remain protected:

- Phase 0 accepted evidence
- Phase 1 accepted evidence
- gate constants
- sensor-validation integrity
- accepted hashes
- existing regression behavior

Do not modify those merely to make the current Phase 2 work easier.

If a Phase 2 change touches shared behavior:
run the relevant regression subset before and after.

========================================================
26. FINAL RELEASE REVIEW
========================================================

Before declaring completion, perform a final review as if you are receiving
this software from an external engineering contractor.

Ask:

PRODUCT
-------
Does the participant understand the system?

UX
--
Can a first-time user complete onboarding without confusion?

DESIGN
------
Does this look like an enterprise product?

SECURITY
--------
Are the new account/security requirements actually enforced?

RELIABILITY
-----------
Can the application launch, close, and reopen reliably?

PACKAGING
---------
Does the installed application behave correctly?

WINDOWS
-------
Do icons, shortcuts, tray, settings, and autostart behave correctly?

DPI
---
Does the UI remain usable at required scaling levels?

QA
--
Can the major invariants be broken without the tests noticing?

EVIDENCE
--------
Can every important closure claim be independently demonstrated?

========================================================
27. FINAL TERMINATION CONDITION
========================================================

DO NOT END THE IMPLEMENTATION SESSION WITH:

- known MATERIAL blockers
- known unresolved startup issues
- known broken onboarding behavior
- known security validation failures
- known participant-facing technical leakage
- known release-blocking UI failures
- known packaging failures
- known test-detected regressions

Continue the fix/review cycle until:

MATERIAL OPEN ITEMS = 0

Then perform the final independent §0.6 review.

If the final reviewer finds a MATERIAL issue:

DO NOT CLOSE.

Fix it.
Test it.
Adversarially challenge it.
Re-review it.

Only when the MATERIALITY GATE is clear may the implementation work be
declared complete.

========================================================
28. REQUIRED FINAL REPORT
========================================================

At the end, produce a concise but evidence-backed report containing:

1. Original observed failures.
2. Root cause of each material failure.
3. Fix applied.
4. Tests added/updated.
5. Adversarial verification.
6. Full regression result.
7. Packaging result.
8. Startup/relaunch result.
9. UI/UX redesign result.
10. Security result.
11. DPI result.
12. Remaining NON-GATING limitations.
13. Remaining MATERIAL OPEN items.
14. Final recommendation:

   MAY CLOSE
   or
   MAY NOT CLOSE

Do not use "MAY CLOSE" unless MATERIAL OPEN ITEMS = 0.

========================================================
29. ABSOLUTE FINAL RULE
========================================================

You are not here to defend previous implementation decisions.

You are here to determine whether GuardianX is actually good enough.

If something is bad:
say it is bad.

If something is broken:
find why.

If something is unnecessary:
remove or simplify it.

If something is merely cosmetic:
do not waste days on it.

If something is material:
DO NOT LET IT SURVIVE.

Think at principal-engineer level.
Build at enterprise-product level.
Test at adversarial level.
Review at CTO level.

NO COMMITS.
NO THRESHOLD CHANGES.
NO TEST WEAKENING.
NO FALSE VERIFICATION.
NO SCOPE CREEP.

THE WORK IS NOT COMPLETE UNTIL THERE ARE ZERO MATERIAL OPEN ITEMS.