# GuardianX — Project Context (Read This Before Anything Else)

This document explains what GuardianX is and why it exists, in plain language, with no schemas, no code, no technical vocabulary. Read it before `AGENT_BRIEFING.md`. Everything technical you'll do later only makes sense in light of the story told here — every rule in the other documents traces back to something explained in this one.

---

## 1. The problem: an attacker who studies you back

Most security software works by watching for known bad patterns — a known virus signature, a known type of malicious traffic. That works until the attacker is a person, not a piece of malware, and a patient one: someone who has gotten inside a system and is now studying how it's watched, specifically so they can learn to avoid tripping any alarm.

The team building GuardianX ran into a specific version of this problem while designing an idea for catching that kind of intruder: build a piece of software that learns what "normal" looks like inside a system, so it can notice when something doesn't match. The obvious way to build that is to let it keep learning from whatever it sees, continuously, so it stays up to date.

That obvious approach has a serious flaw. If the system keeps learning from live activity, and an attacker knows that, the attacker doesn't need to hide from it — they can slowly *teach* it. Act a little unusual, wait, act a little more unusual, wait. If the system keeps absorbing that behavior as new data and updating its idea of "normal" to include it, the attacker eventually gets the system to agree that their presence is fine. The very thing meant to catch them becomes something they can quietly retrain, from the inside, using nothing but time and patience.

## 2. The fix: a mind that stops changing

The fix the team landed on: build the "what does normal look like" model once, using a fixed, trusted collection of real behavior gathered ahead of time — and then **seal it**. Once sealed, it stops learning. It keeps making judgments, but nothing it sees afterward changes its underlying sense of what's normal.

This is the same idea behind how large language models like ChatGPT or Claude actually work, and it's worth understanding precisely because it's the reassurance that makes this whole design trustworthy. Those systems are trained once, on a huge, carefully assembled body of material, and then the training stops — they are "frozen." When you have a conversation with one afterward, nothing you type rewires the model underneath. It can respond to you, even remember things within one conversation, but it cannot be permanently reprogrammed by talking to it. That's exactly the property GuardianX needs: an attacker can interact with a sealed model all day long and never once change what it considers normal, because that was locked in before the attacker ever showed up.

The catch — and it's the whole reason the current stage of work exists — is that this only works if the *one* training run, before sealing, was done on data worth trusting. A sealed model trained on bad data is permanently bad. There's no live feedback loop to gradually correct it later, on purpose, because that feedback loop is exactly the vulnerability being designed away. So the one-time material it learns from has to be right the first time.

## 3. What "normal" means for a person, not a network

The specific thing GuardianX is learning to recognize isn't network traffic patterns — it's a person's own physical, unconscious rhythm at a keyboard and mouse. Everyone has one, and it's remarkably personal: how fast someone types, whether they tend to click twice quickly or once deliberately, how their mouse drifts while they're thinking rather than acting, which corner of the screen their eyes and hand keep returning to out of habit. None of this is something people do on purpose or could easily fake if they tried — it's closer to a walking gait or a signature than a password.

The idea is that if the sealed model has genuinely learned what *your* rhythm looks like, then someone else sitting at your laptop — even with your password typed correctly — moves differently enough, underneath the surface, that it doesn't add up. That mismatch is the signal GuardianX is ultimately meant to catch.

## 4. Why nothing can be sealed yet — the missing ingredient

None of that works without a first step that has nothing to do with detecting intrusions at all: before you can seal a model's understanding of "normal," something has to actually go collect what normal looks like, from real people, in enough volume and enough cleanliness that the training run produces something worth sealing in the first place.

That collection effort — not the detection system, not the sealed model, just the work of gathering real people's behavioral rhythm, honestly and carefully — is **Stage 1**, and it's the entire subject of everything being built right now. There is no detection happening yet. Nothing is being flagged as suspicious yet. This stage only produces raw material: a trustworthy library of "here is what this person's rhythm looks like," attached to enough different people that a later training run can actually tell one rhythm apart from another.

A separate, later effort — Stage 2, not part of this work — is where that collected material actually gets used to train and then seal the detection model. Stage 1 has one job: make sure that when Stage 2 happens, it has something worth training on.

## 5. Stage 1, walked through as one person's experience

Concretely, here's what Stage 1 looks like from the point of view of someone taking part, start to finish:

They download and run a small installer. The first thing that opens is a simple, clearly-branded GuardianX screen — nothing is measured yet, this is just the app introducing itself. Right away it offers one convenience: a checkbox to have GuardianX open automatically whenever the laptop starts, so remembering to start a session isn't something they have to think about every morning. It's on by default but entirely their choice, and they can change their mind later. The installer also gives GuardianX its own icon in the Start menu and offers a one-click way to pin that icon to the taskbar for easy access — Windows itself doesn't let an installer do that pinning silently, so it's a specific button the person clicks once, not something that just happens on its own.

Then comes a plain welcome, followed by a short instructions page they're asked to actually read: what the app measures (timing and rhythm, never actual content), what it never touches, and roughly what's coming next. After that is the consent screen — the terms of the study, including who's actually running it (this is a research project out of the Egyptian Chinese University) — with a checkbox that has to be ticked before anything else can happen.

Next they set up an account: their first name, roughly how old they are, what field they work or study in, an email address, and a password, typed twice so a typo doesn't lock them out of it later. That account isn't used to watch anything about them — it exists purely so that if they ever reinstall the app on the same laptop, or need to recover access, they can prove it's really them without starting over as a brand-new, disconnected participant.

Then come the three security questions from §7: they write their own three questions and their own answers, and the app is explicit about why — write down something you're confident you'll still remember weeks or months from now, because these only get asked again if the system doesn't recognize the network you're on or the time of day you're working.

Before anything is actually submitted, one last screen shows everything they just entered — first name, age, field, email, the study terms they agreed to, and the three questions they wrote (never the answers, and never the password) — so they can catch a mistake before it's locked in.

Only after that does a short set of session instructions appear, explaining what happens next in plain terms: pressing "Start Session" is what actually turns measurement on, "End Session" (or just shutting the laptop down) turns it off, and a small tray icon shows whether it's currently running. The app then settles into a ready state — installed, enrolled, sitting quietly, waiting for them to press Start whenever they actually begin working.

From the moment they press Start, a small indicator shows the helper is active, and from then on, it's quietly timing keystrokes, watching mouse movement and clicks, and noticing which parts of the screen get used most — all in the background, without slowing anything down or getting in the way. It never once records what they actually typed or a picture of their screen — only the rhythm and pattern of the activity.

About once a minute, it quietly sends a small summary of that rhythm to a central computer that's collecting this from everyone taking part. It doesn't wait until the end of a long session to send everything at once — that would mean a crash or a closed laptop lid could lose an entire session's worth of data. Instead it trickles a little at a time, so the most that could ever be lost is the last minute or so. If someone wants to stop at any point, one click pauses everything immediately, and nothing more is collected until they choose to resume; pressing End Session (or shutting the laptop down) closes it out properly.

## 6. What the people running this can see, and can't

There's a small back-office tool for the people overseeing collection — not a public dashboard, just something for the handful of trusted people managing the project. Two kinds of access exist: one type of person can do everything, including removing a participant's data entirely if they ask to withdraw; the other type can look at the collected data and pull reports from it, but can't delete anything or manage who else has access. That split exists so that the ability to permanently remove someone's data is deliberately narrow, not something every person with a login can do casually. The same restricted access also lets them clear a participant's lock if the automatic checks in §7 ever get someone genuinely stuck, without needing to delete anything about them.

There's also a simple overview with a handful of charts — how many people took part today, how measurements are trending over time, that kind of thing. This exists mainly so the people running the project can sanity-check that collection is actually going well — participation isn't dropping off, the numbers being recorded look sane — not to analyze anyone's behavior in a security sense. That analysis only happens later, in Stage 2, on the finished collected dataset as a whole.

## 7. Making sure it's really you, every time you sit down

Because everything Stage 2 eventually learns depends on each labeled session genuinely belonging to the person it says it belongs to, Stage 1 also does something small and quiet to protect that, in two parts.

The first part happens once, the very first time someone uses the laptop: right after they agree to take part, the app asks them to write down three questions — and answers — that only they would know. Not picked from a list, their own words, in their own hands. Nobody else ever sees these again, not even the people running the study — the app only ever checks whether a later answer matches, it never displays what was written down.

From then on, each time they start a new session, the system quietly checks two things about the situation: is this the network they usually connect from, and is this roughly the time of day they usually work. Both change for innocent reasons all the time — someone works late one night, or takes their laptop to a coffee shop — so either one changing on its own isn't unusual. But if *either* one looks different from what's normal for that person, the system pauses and asks them to answer their three questions before the session is allowed to start.

Get all three right, and the session continues exactly like normal — nobody is accused of anything; this will happen routinely to people who just changed networks or are working an odd hour. Get them wrong enough times in a row, though, and the system locks that participant out of starting a new session until one of the two trusted people running the project manually clears it. That's a deliberate trade-off: it's a little less convenient than an emailed code that resends itself, but a code sitting in an inbox can be read by anyone who picks up an unlocked phone; three questions only the real participant ever wrote down can't be intercepted that way.

It's a plain, rule-based check throughout: it compares today's network and time of day against a running record of what's normal for that one participant, and it has nothing to do with the eventual sealed model — nothing here watches behavior or decides anything is "suspicious" in a security sense.

A brand-new participant isn't checked at all for their first handful of sessions — there's nothing yet to compare against, so the system just quietly builds that running record first, silently, before the check ever turns on.

## 8. Why almost no one's real name is anywhere near the data

Because the entire point of the later training step is to learn "what does this specific person's rhythm look like," the actual data that matters is rhythm patterns tied to an anonymous reference code — never a name sitting next to it. A participant's first name is kept in exactly one separate, tightly restricted place, purely as a record of who agreed to take part and when — never anywhere near the behavioral data itself, and never something that gets pulled into the material used for training later. Only a first name is collected in the first place, not a full legal name — one more deliberate reduction in what's exposed if that record were ever seen by the wrong person. If someone only ever saw the behavioral records, they'd have no way to connect any of it back to a real person. The email address collected at sign-up, and the three security questions and answers from §7, live in that exact same restricted place, for the same reason — and even there, the answers themselves are stored scrambled in a one-way form that nobody, including the project's own team, can ever read back out. All the system can do with a stored answer is check whether a newly typed one matches it.

There is exactly one deliberate door in this wall: the person with full administrative access can look up one participant's first name and email at a time, on demand, when they genuinely need to — and every time they do, that lookup itself gets written down, so there's a record of who was looked up and when. Nobody else running the day-to-day dashboard can see it, and it's never pulled into anything used for training. It exists because a real project sometimes needs to know who a specific participant is — to follow up with them, say — not because the wall around the data got any less real.

## 9. The honest risks, in plain terms

A few things about this are worth being upfront about, rather than glossing over:

**It looks a little like something suspicious.** The technique used to notice typing and click rhythm in the background is, mechanically, very close to what a keylogger does — even though this software never records what's actually typed, just its timing. That means security software on a participant's laptop might get suspicious of it, and that has to be handled honestly: told to participants plainly up front, and tested carefully so it doesn't quietly get blocked without anyone noticing.

**Getting the "how often to check in" rhythm right takes real testing, not a guess.** The helper looks at behavior in short repeating windows — about a minute at a time, currently — before deciding it's seen enough to send in a summary. Too short a window and one distracted pause looks like a meaningful change in behavior; too long a window and real detail gets blurred away. The right length isn't something to lock in from a first guess — it needs to be checked against real collected data before being finalized.

**Different laptops make raw numbers misleading unless corrected for.** Two participants' laptops are never really the same — different screen sizes, different amounts of memory, different everything. A raw measurement (like "used 4GB of memory" or "clicked at this exact pixel") means something completely different on two different machines. Everything collected has to be converted into a form that's fairly comparable across very different hardware before it's trustworthy.

**The "is this really you" check can be wrong in both directions, and it now depends on a participant remembering their own answers.** The network/time-of-day comparison in §7 is a coarse, rule-based guess, not a certainty — it can occasionally ask someone to confirm themselves when nothing was actually wrong (they just switched networks, or worked an odd hour), and in principle it could also miss a genuine mismatch if neither signal happened to change. There's no more emailed code to fall back on, so the real new risk is a participant forgetting the answers they wrote down on day one — that's a hard lockout requiring a person from the project to step in, not something that fixes itself, which means the three questions have to be simple enough to remember months later, not clever.

**Losing every one of the three security answers is a hard stop, eventually.** They protect two different things now: logging back in if the app ever gets reinstalled, and clearing the day-to-day network/time check from §7. A participant who forgets their password can still reset it themselves using the three answers — but a participant who forgets those too needs an actual person from the project to step in, since by design there's no automatic recovery for the one thing meant to prove it's really them.

## 10. Where this leads

Once Stage 1 has produced a solid, clean, sufficiently varied library of real people's behavioral rhythm — honestly labeled, honestly collected, with consent handled properly — that library becomes the one and only material Stage 2 trains on. After that training run, the resulting model is sealed, exactly as described in §2. From that point forward, GuardianX can watch a live system and notice when someone's rhythm doesn't match who they're claiming to be — and because its sense of "normal" was locked in before it was ever exposed to a live attacker, there is no version of "talk it into thinking I'm normal" available to someone trying to get past it.

Everything in `AGENT_BRIEFING.md` and `IMPLEMENTATION_DIRECTIVE.md` is about building the part of this story described in §5 and §6 — carefully, honestly, and in a way that produces data worth sealing a model on. That's the whole job.
