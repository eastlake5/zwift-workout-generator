"""Coaching text events.

Events are (offset_s, message, priority); priority 1 = essential, 2 = normal,
3 = optional. After placement the per-hour rate is brought into 20–60/h (T1)
by dropping optional events first or adding steady-state reminders.
"""
from __future__ import annotations

import math
from typing import List, Optional, Tuple

from .model import Seg, Workout, fmt_dur, pct, zone_of

MAX_LEN = 100       # T2
MIN_GAP = 10        # T2
RATE_MIN, RATE_MAX = 20, 60  # events per hour (T1)
RATE_FILL = RATE_MIN         # sparse workouts are topped up only to the T1 floor, so
                             # steady stretches can stay quiet

T = {
    "welcome": ["Welcome to {name}.", "Hi! Today's session: {name}.", "Let's get started with {name}."],
    "overview": ["Main set: {summary}.", "Today's plan: {summary}.", "Here's the plan: {summary}."],
    "wu_end": ["Warmup is almost done. Get ready.", "Last bit of warmup. Time to focus.",
               "Warmup wrapping up. The main work is coming."],
    "preview": ["Next up: {what}.", "Coming up: {what}. Get ready.", "Get set: {what} starts soon."],
    "preview_more": ["Next up: {what}. {k} more after that.", "Coming up: {what}, then {k} to go.",
                     "Get ready: {what}. Still {k} more after this one."],
    "preview_final": ["Last one coming up: {what}. Make it count!", "Final effort next: {what}. Get ready!"],
    "work": ["{label}: {pct}% FTP for {dur}{cad}.", "Go! {pct}% FTP for {dur}{cad}.",
             "Into it: {label} at {pct}% FTP for {dur}{cad}."],
    "rep": ["Rep {i} of {n}: {pct}% FTP for {dur}{cad}.", "Rep {i}/{n}. Hold {pct}% FTP for {dur}{cad}.",
            "Here we go, rep {i} of {n} at {pct}% FTP{cad}."],
    # cadence changes inside one sustained effort (blocks.cadence_changes)
    "cad_first": ["Block {i} of {n}: {pct}% FTP for {total}. Start at {c} rpm; the cadence will change, the power won't.",
                  "Block {i}/{n} at {pct}% FTP. {c} rpm to begin. Watch for the cadence shifts!",
                  "Here we go, block {i} of {n}: hold {pct}% FTP for {total}, starting at {c} rpm."],
    "cad_first_last": ["Last block! {pct}% FTP for {total}, starting at {c} rpm.",
                       "Final block: {pct}% FTP, {c} rpm to start. Same game, finish strong!"],
    "cad_up": ["Shift up: {c} rpm, same {pct}% FTP. Quick feet!", "Spin it up to {c} rpm for {dur}. Keep the power steady.",
               "Up to {c} rpm now. Light and smooth, power stays at {pct}%.", "Cadence up: {c} rpm for {dur}. Stay relaxed!"],
    "cad_down": ["Back to {c} rpm, same power.", "Settle at {c} rpm for {dur}. Hold {pct}% FTP.",
                 "Ease the cadence to {c} rpm. Power stays put.", "{c} rpm again for {dur}. Smooth and steady."],
    "cad_shift_n": ["Block {i}, change {j} of {m}: {c} rpm for {dur}, same power.",
                    "Change {j}/{m} in block {i}: now {c} rpm. Keep {pct}% FTP."],
    "cad_down_low": ["Big gear now: {c} rpm at {pct}% FTP. Push through the whole stroke!",
                     "Drop to {c} rpm for {dur}. Strong and seated!", "Shift into a big gear: {c} rpm, same power."],
    "last_rep": ["Last one! {pct}% FTP for {dur}.", "Final rep. Finish strong at {pct}% FTP.",
                 "Last rep at {pct}% FTP. Make it count!"],
    "half": ["Halfway through {which}! {left} left at {pct}% FTP.", "Half done, {left} to go. Hold {pct}%.",
             "Halfway point of {which}. Stay smooth at {pct}%."],
    "one_min": ["One minute left in {which}!", "60 seconds to go at {pct}%. Hold it!",
                "Final minute of {which}. Stay on target!"],
    # recoveries carry the plan: what comes next and when
    "recover_next": ["Recover. Rep {i} of {n} starts in {t}.", "Easy spin. {k} to go after this break.",
                     "Nice work! Breathe and reset, rep {i} is in {t}."],
    "recover_last": ["Recover. The next one is the last!", "Easy now. One more to go!",
                     "Spin it out. Last rep coming in {t}."],
    "recover_done": ["Set complete! Spin easy.", "That's the set done. Great work!",
                     "Done with this set. Breathe and recover."],
    "rest_blocks": ["Recover for {t}. {k} {u}s to go.", "Nice! Easy spin for {t}, then {k} more {u}s.",
                    "Good work! {t} easy now. {k} {u}s still to come."],
    "rest_last": ["Recover for {t}. Last {u} next!", "Easy {t} now. One {u} left!",
                  "Great work so far. {t} to recover, then the final {u}."],
    "rest_plain": ["Recover. Spin easy.", "Easy now. Keep the legs turning.", "Nice. Recover and breathe."],
    "set_start": ["Set {si} of {sn}: {reps} x {on}s at {pct}% FTP, {off}s easy{cad}.",
                  "Set {si}/{sn}. {reps} efforts of {on}s at {pct}% FTP{cad}.",
                  "Here comes set {si} of {sn}: {on}s on, {off}s off, {reps} times."],
    "set_start1": ["{reps} x {on}s at {pct}% FTP with {off}s easy{cad}.",
                   "{reps} efforts: {on}s at {pct}% FTP, {off}s recovery{cad}."],
    "set_half": ["{k} down, {r} to go in this set!", "Halfway through the set: {r} left. Keep going!",
                 "{k} done, {r} more. Stay sharp!"],
    "set_last": ["Last effort of the set!", "Final one in this set. Go!", "Last one here. Empty the tank."],
    "set_last_n": ["Last effort of set {si}!", "Final one in set {si}. Go!", "Last one of set {si} of {sn}. Empty the tank!"],
    # a block identical to an earlier one: say how much is left instead of repeating
    "work_more": ["{pct}% FTP for {dur}{cad}. {k} more after this one.", "Same again: {pct}% for {dur}{cad}. {k} to go after it.",
                  "Next one: {dur} at {pct}% FTP{cad}. Then {k} more."],
    "work_final": ["Final block: {pct}% FTP for {dur}{cad}. Bring it home!", "Last one: {dur} at {pct}%{cad}. Finish strong!"],
    "one_min_more": ["One minute left! Then {k} more to go.", "60 seconds to go here, {k} still to come.",
                     "Final minute of this one. {k} more after it!"],
    "one_min_final": ["Final minute of the main set! Hold {pct}%.", "One minute left of the hard work. Finish it!",
                      "Last 60 seconds of the main set. Bring it home!"],
    "ou_start": ["Over-unders: {under}% FTP under, {over}% FTP over.",
                 "Block {i} of {n}: unders at {under}%, overs at {over}% FTP.",
                 "Over-under block {i} of {n}. Settle at {under}% FTP."],
    "ou_over": ["Over {k} of {n}! Lift to {over}% FTP.", "Surge {k}/{n} to {over}% FTP.",
                "Up to {over}% FTP now, over {k} of {n}."],
    "ou_last": ["Last over of this block!", "Final surge in this block.", "One more over. Dig in."],
    # two powers below FTP, back to back (blocks.sst_over_under)
    "sst_first": ["Block {i} of {n}: {total} without a break, between {pct}% and {other}% FTP. {pct}% first.",
                  "Block {i}/{n}: {total}, switching between {pct}% and {other}% FTP. Start at {pct}%."],
    "sst_first_one": ["{total} without a break, between {pct}% and {other}% FTP. Start at {pct}%.",
                      "One long block: {total}, switching between {pct}% and {other}% FTP. {pct}% first."],
    "sst_up": ["Up to {pct}% FTP for {dur}. Still under control.", "Lift it: {pct}% FTP for {dur}.",
               "A notch harder: {dur} at {pct}% FTP.", "Back up to {pct}% FTP for {dur}. Smooth change."],
    "sst_down": ["Ease to {pct}% FTP for {dur}. Not a rest, keep working.", "Down to {pct}% FTP for {dur}. Stay on it.",
                 "Settle at {pct}% FTP for {dur} and steady your breathing.", "A little easier: {dur} at {pct}% FTP."],
    "sst_up_n": ["Change {j} of {m} in block {i}: up to {pct}% FTP.", "Block {i}, change {j}/{m}: lift to {pct}% FTP for {dur}."],
    "sst_down_n": ["Change {j} of {m} in block {i}: ease to {pct}% FTP.",
                   "Block {i}, change {j}/{m}: down to {pct}% FTP for {dur}."],
    "sst_last": ["Last change of block {i}: {pct}% FTP for {dur}. Finish it off!",
                 "Final {dur} of block {i} at {pct}% FTP. Hold on!"],
    # efforts whose power changes smoothly (blocks.ramps)
    "ramp_first": ["Ramp {i} of {n}: build from {a}% to {b}% FTP over {dur}.",
                   "Ramp {i}/{n}. Start at {a}% FTP, finish at {b}% in {dur}. Don't rush it.",
                   "Here comes ramp {i} of {n}: {a}% to {b}% FTP over {dur}."],
    "ramp_first_last": ["Last ramp! {a}% to {b}% FTP over {dur}.", "Final ramp: build from {a}% to {b}% FTP in {dur}."],
    "ramp_again": ["Back to {a}% and build again: {b}% FTP after {dur}.", "Reset to {a}% FTP, then climb to {b}% over {dur}.",
                   "And again: {a}% to {b}% FTP over {dur}."],
    "ramp_again_n": ["Part {j} of {m} in set {i}: {a}% to {b}% FTP again.", "Set {i}, part {j}/{m}: build from {a}% to {b}% FTP."],
    "ramp_down": ["Over the top. Now ease down from {a}% to {b}% FTP over {dur}.",
                  "Down the other side: {a}% to {b}% FTP over {dur}. Keep the pressure on.",
                  "Power comes down slowly now, {a}% to {b}% FTP. Not a rest yet."],
    "ramp_down_n": ["Part {j} of {m} in set {i}: ease from {a}% to {b}% FTP.", "Set {i}, part {j}/{m}: down from {a}% to {b}% FTP."],
    "ramp_half": ["Halfway up ramp {i}: about {mid}% FTP now, {left} to go.", "Around {mid}% FTP now. Still climbing for {left}."],
    "ramp_top": ["30 seconds to the top of ramp {i}. {b}% FTP is close!", "Nearly at {b}% FTP. Last 30 seconds of this ramp!"],
    # rounds of short repeats and a long hold (blocks.mixed_rounds)
    "round_hold": ["Round {i} of {n}: hold {pct}% FTP for {dur}.", "Round {i}/{n}, the long part: {dur} at {pct}% FTP."],
    "round_hold_last": ["Last long hold: {pct}% FTP for {dur}.", "Final round: {dur} at {pct}% FTP. Stay smooth."],
    "round_gap": ["Quick break. Then {reps} x {on}s to finish round {i}.", "{t} easy, then the hard part of round {i}."],
    "round_reps_last": ["Last one of round {i}! The long hold comes right after.",
                        "One more in round {i}, then straight into the hold."],
    # attack + hold sets (blocks.attack_hold): "open" attacks first, "late" attacks last
    "atk_open": ["Attack {i} of {n}! {pct}% FTP for {dur}, then hold.", "Go! Attack {i}/{n}: {dur} at {pct}% FTP.",
                 "Jump! {dur} at {pct}% FTP. Attack {i} of {n}."],
    "atk_open_last": ["Last attack! {pct}% FTP for {dur}, then hold it home.",
                      "Final attack: {dur} at {pct}% FTP. Make it stick!"],
    "atk_hold": ["You're away! Hold {pct}% FTP for {dur}.", "Gap made. Settle at {pct}% FTP for {dur}.",
                 "Now stay away: {dur} at {pct}% FTP.", "No rest yet. {pct}% FTP for {dur}."],
    "atk_hold_n": ["Hold {i} of {n}: {pct}% FTP for {dur}.", "Hold {i}/{n}. Stay away at {pct}% FTP for {dur}."],
    "atk_late_hold": ["Set {i} of {n}: {pct}% FTP for {dur}, then attack.",
                      "Set {i}/{n}. Hold {pct}% FTP for {dur} and save a little for the end."],
    "atk_late_hold_last": ["Last set: {pct}% FTP for {dur}, then one final attack.",
                           "Final set! Hold {pct}% FTP for {dur} and get ready to attack."],
    "atk_soon": ["Attack {i} of {n} in 15 seconds. Get ready!", "15 seconds until attack {i}/{n}!"],
    "atk_late": ["Attack! {pct}% FTP for {dur}.", "Go now! {dur} at {pct}% FTP.", "Attack {i} of {n}: {pct}% FTP for {dur}!",
                 "Make your move {i}/{n}! {pct}% FTP for {dur}."],
    "atk_late_last": ["Last attack! {pct}% FTP for {dur}. Empty the tank!", "Final move: {dur} at {pct}% FTP. All in!"],
    "surge_base": ["Block {i} of {n}: settle at {base}% FTP.", "Find your rhythm at {base}% FTP.",
                   "Steady {base}% FTP. Surges are coming."],
    "surge": ["Surge {k} of {n}! {over}% FTP for {on}s.", "Attack! {over}% FTP for {on}s. That's {k} of {n}.",
              "Kick {k}/{n} to {over}% FTP!"],
    "surge_last": ["Last surge of this block!", "Final kick. Go!"],
    "pickup": ["Pickup {k} of {n}: {over}% FTP for {on}s.", "Lift to {over}% FTP for {on}s ({k}/{n}), then settle back.",
               "Short pickup {k} of {n}, {over}% FTP. Stay smooth."],
    "settle": ["Back to {base}% FTP. {left} more to come.", "Ease back to {base}%. {left} to go.",
               "Return to {base}% FTP and relax. {left} left."],
    "pickup_last": ["Last pickup of this set.", "Final pickup here. Smooth and controlled."],
    "cool": ["Great work! Cool down and spin easy.", "That's the hard part done. Easy spin now.",
             "Well done. Time to cool down."],
    "cool_end": ["Thanks for riding. See you next time.", "Nice job today. Stretch and refuel.",
                 "Session complete soon. Great effort."],
    "filler": ["Settle into an easy endurance pace, {pct}% FTP.", "Endurance pace now, around {pct}% FTP.",
               "Easy aerobic riding at {pct}% FTP."],
    "freeride": ["Free ride for {dur}: {note}.", "Free ride section, {dur}. {Note}.", "No target now: {note} for {dur}."],
    "activation": ["Openers: a few short efforts to wake up the legs.", "Time for some openers.",
                   "Quick openers to prime the legs."],
    "finish": ["Aerobic finish: {dur} at {pct}% FTP. Smooth and steady to build endurance.",
               "Now an aerobic finish, {dur} at {pct}% FTP. Relax and keep a steady rhythm.",
               "Main set done. Finish with {dur} of steady endurance at {pct}% FTP."],
    "primer": ["Primer: {desc} to open the legs.", "Time to prime the legs: {desc}.",
               "A quick primer before the main set: {desc}."],
    "primer_step": ["Step up to {pct}% FTP.", "Next step: {pct}% FTP.", "Up again, {pct}% FTP."],
    "primer_done": ["Primer done. Spin easy, the main set is next.", "Legs are open. Easy spin now.",
                    "Nice. Recover easy before the main set."],
    # ---- quiet-stretch messages, chosen by context in _fill()
    # progress inside a steady segment, by phase of the segment
    "prog_early": ["{el} in. {left} to go at {pct}%.", "Settled in? {left} left in {which}.",
                   "{el} done. Find your rhythm for the next {left}."],
    "prog_mid": ["{el} in, {left} to go in {which}.", "{left} left at {pct}% FTP. Nice and steady.",
                 "{el} down, {left} more. Keep it rolling."],
    "prog_late": ["Only {left} left in {which}!", "{left} to go. Stay with it!",
                  "Closing in: {left} left at {pct}%. Strong finish!"],
    # progress of the whole session
    "prog_wo": ["{done}% of today's workout done!", "{wo_left} left in today's session.",
                "{wo_el} in the books. {wo_left} to go!"],
    # what is coming, from an easy stretch
    "ahead": ["Coming up in {t}: {what}. Keep this part easy.", "After this: {what}. Save your legs.",
              "{what} starts in {t}. Stay relaxed until then."],
    # perceived effort, by zone
    "feel_z1": ["This should feel very easy. Let the legs recover.", "Barely any pressure on the pedals. Recovery pace.",
                "Easy enough to chat freely. That's the point."],
    "feel_z2": ["Conversational pace: you could talk in full sentences.",
                "Comfortable and sustainable. You could ride like this for hours.",
                "Breathing calm and even here. Classic endurance."],
    "feel_z3": ["Tempo: short sentences only. Comfortably hard.", "You should feel the work, but stay in control.",
                "Steady pressure. Talking is possible, but you'd rather not."],
    "feel_z4": ["Hard, focused, but sustainable. Stay controlled.", "A few words at a time at most. Lock it in!",
                "Hard but steady. Don't let it creep above {pct}%."],
    # inside an interval set
    "set_prog": ["Rep {k} of {n} in this set. Keep the quality!", "{d} done, {r} to go in this set!",
                 "Stay sharp: rep {k} of {n}."],
    # ---- stage 3: purpose (why), technique (tech), motivation (mind)
    # purpose of the session / of a segment's zone
    "why_recovery": ["Today is about recovery. Keep it truly easy so you're fresh for the next hard day.",
                     "Easy spinning gets the blood flowing and helps you bounce back. No heroics today!",
                     "Recovery rides only work if they stay easy. Resist the urge to push."],
    "why_endurance": ["Long steady riding builds your aerobic engine: more capillaries, better fat use.",
                      "Endurance is the foundation everything else sits on. Patience is the workout today.",
                      "Steady Zone 2 teaches your body to ride longer for less effort.",
                      "Hours at this pace are what make the hard days possible.",
                      "Easy enough to sustain, hard enough to build. That's endurance."],
    "why_tempo": ["Tempo builds muscular endurance: holding a strong pace for a long time.",
                  "Tempo is where you learn to stay strong and steady once it starts to feel like work.",
                  "Solid tempo time raises your cruising speed for long rides and races.",
                  "Tempo teaches you to be comfortable being a little uncomfortable."],
    "why_threshold": ["Threshold work lifts the power you can hold for about an hour.",
                      "Time near FTP trains your body to clear lactate as fast as it makes it.",
                      "This is the bread and butter of getting faster: sustained, controlled hard riding."],
    "why_vo2": ["VO2max efforts raise the ceiling of your aerobic engine.",
                "These efforts train your heart and lungs to deliver more oxygen. They should feel hard!",
                "Big efforts, full recoveries: quality beats everything today."],
    "why_anaerobic": ["Short, very hard efforts build the punch for attacks, short climbs and sprints.",
                      "Anaerobic capacity is your book of matches. Today we add a few more!",
                      "These efforts are brutal but brief. Go all in, then recover fully."],
    "why_mixed": ["Mixed intensities today, just like a real race or group ride.",
                  "Changing pace trains you to respond to surges and recover on the move.",
                  "A bit of everything today: every zone gets some work."],
    "why_over_under": ["Over-unders: the overs build up lactate, the unders teach you to clear it while riding hard.",
                       "Over-unders mimic racing: surge over threshold, then recover without backing off."],
    "why_sst": ["Sweet spot work: lots of quality time just under FTP, without the cost of going over it.",
                "Small changes of power below FTP keep the load high and teach you to settle while working."],
    "why_pyramid": ["A pyramid today: the efforts build up, then come back down. Pace the top carefully.",
                    "Pyramids teach pacing. Don't burn it all on the way up!"],
    "why_ladder": ["A ladder today: each step a little harder. Smooth transitions, no spikes.",
                   "Ladders build gradually. Stay patient early so the top steps are strong."],
    "why_micro": ["Short on, short off: lots of time at high intensity with brief recoveries.",
                  "Micro-intervals pile up quality time at high power without the deep fatigue."],
    "why_surges": ["Surges in steady riding: learn to answer a change of pace and settle back quickly.",
                   "Like a group ride: hold your pace, cover the moves, then settle back in."],
    "why_ramps": ["Ramps raise the load smoothly. Start relaxed: the hard part is at the end.",
                  "Building power gradually teaches pacing and how each level feels."],
    "why_rounds": ["Short hard repeats and a long hold in every round: riding steady on tired legs.",
                   "Each round mixes punch and endurance, like the hard parts of a race."],
    "why_attacks": ["Attacks like in a race: go hard, then keep riding near your limit without a rest.",
                    "Today trains the hard part of racing: changing pace when you are already working."],
    "why_cadence": ["Cadence work today: pedaling well across a range of rpm makes you more efficient.",
                    "Changing cadence trains your legs and your coordination. Smooth is the goal."],
    # technique, by cadence
    "tech_high": ["High cadence: smooth circles, keep your hips still on the saddle.",
                  "Spin it up at {cad} rpm. Light pressure, quick feet.", "Fast legs, relaxed upper body. No bouncing!"],
    "tech_low": ["Low cadence, big gear: push through the whole stroke at {cad} rpm.",
                 "Strength work: stay seated, core engaged, upper body quiet.",
                 "Drive the pedals over the top. Smooth and powerful at {cad} rpm."],
    "tech_free": ["Think smooth circles: pull through the bottom of the stroke.",
                  "Let your cadence settle where it feels efficient, around 85-95 rpm.",
                  "Keep the pressure even all the way around the pedal stroke.",
                  "Quiet upper body. All the work happens in the legs.",
                  "Smooth pedaling saves energy. No stomping on the pedals.",
                  "Light hands, relaxed arms, steady legs.",
                  "Feel the push from 12 to 5 o'clock, then sweep through the bottom.",
                  "Stay seated and keep the power even. Smooth is fast."],
    # motivation: hard (Z3+) late in a segment, easy riding, inside interval sets
    "mind_hard": ["This is where the work counts. Stay with it!", "Stay strong! You've done harder than this.",
                  "Dig in. Every minute here makes you stronger!", "Breathe, focus, hold it. You've got this!",
                  "Stay in the moment. Just this minute, then the next.", "Strong legs, calm mind. Keep it locked in!",
                  "You're tougher than this block. Keep pushing!"],
    "mind_easy": ["Settle in and enjoy the ride.", "Steady wins today. No need to push.",
                  "Find a calm rhythm and let the minutes roll by.", "Patience pays. Steady to the end!",
                  "This is the easy part of getting fit. Enjoy it!", "Nothing heroic needed. Just keep turning the pedals.",
                  "Ride your own pace. Consistency builds fitness!"],
    "mind_set": ["Quality over everything. Make each one count!", "Stay focused. Same power every rep!",
                 "Hurts? That's the point. Keep going!", "Strong and smooth. You're doing great!"],
    # body care: rationed (Q1)
    "care_body": ["Stay relaxed and keep a smooth pedal stroke.", "Check your posture and breathing.",
                  "Shoulders down, elbows soft.", "Loosen your grip on the bars.",
                  "Deep breath in, long breath out.", "Good rhythm. Keep it steady."],
    "care_drink": ["Stay on top of your hydration.", "Good moment for a drink while it's steady.",
                   "Grab a sip of your bottle now."],
}


def _fit(s: str) -> str:
    if len(s) > MAX_LEN:
        s = s[: MAX_LEN - 3].rsplit(" ", 1)[0].rstrip(",;:") + "..."
    return s


def _pick(rng, used: set, key: str, **kw) -> Optional[str]:
    """A variant of T[key] not yet used in this workout (Q2), or None."""
    vs = list(T[key])
    rng.shuffle(vs)
    for v in vs:
        m = _fit(v.format(**kw))
        if m not in used:
            used.add(m)
            return m
    return None


def _msg(rng, used: set, key: str, **kw) -> str:
    m = _pick(rng, used, key, **kw)
    return m if m is not None else _fit(rng.choice(T[key]).format(**kw))


def _human(sec: float) -> str:
    """Spoken duration: '45 sec', '1 min', '12 min'."""
    sec = int(round(sec))
    if sec < 60:
        return f"{max(5, sec // 5 * 5)} sec"
    return f"{int(round(sec / 60.0))} min"


def _cad(c: Optional[int]) -> str:
    return f" at {c} rpm" if c else ""


def _describe(s: Seg) -> str:
    if s.kind == "intervals":
        if s.note == "ou":
            return f"over-unders ({s.on}s at {pct(s.on_p)}%)"
        if s.note == "surge":
            return f"surges ({s.on}s at {pct(s.on_p)}%)"
        if s.note == "pickup":
            return f"pickups ({s.on}s at {pct(s.on_p)}%)"
        return f"{s.reps} x {fmt_dur(s.on)} at {pct(s.on_p)}% FTP"
    if s.note == "under":
        return f"over-unders from {pct(s.p)}% FTP"
    if s.kind == "freeride":
        return "a free-ride section"
    if s.note == "cad-first":
        return f"{fmt_dur(s.group_dur)} at {pct(s.p)}% FTP with cadence changes"
    if s.kind == "ramp":
        return f"{fmt_dur(s.dur)} building from {pct(s.lo)}% to {pct(s.hi)}% FTP"
    if s.note == "sst-first":
        return f"{fmt_dur(s.group_dur)} of sweet spot work from {pct(s.p)}% FTP"
    if s.note == "attack-open":
        return f"{fmt_dur(s.dur)} attack at {pct(s.p)}% FTP into a hold"
    if s.note == "hold-late":
        return f"{fmt_dur(s.dur)} at {pct(s.p)}% FTP with a closing attack"
    return f"{fmt_dur(s.dur)} at {pct(s.p)}% FTP{_cad(s.cad)}"


CAD_SHIFT = ("cad-up", "cad-down")   # cadence switches inside one effort: not a new effort
SST_SHIFT = ("sst-up", "sst-down")  # power switches inside one sweet spot block
RAMP_MORE = ("ramp-again", "ramp-down")   # later parts of one ramp effort
ROUND_REPS = ("round-reps-open", "round-reps-late")   # counted with the hold of their round
NOT_COUNTED = CAD_SHIFT + SST_SHIFT + RAMP_MORE + ROUND_REPS + ("attack-open", "attack-late")   # an attack and its hold count as one effort


def _blocks_after(segs, i) -> Tuple[int, str]:
    """(count, unit) of what is still to come after segment i: main-set blocks when the rest of
    the main set has several, otherwise efforts (work segments of >= 1 min, and ramps of any length)."""
    later = [s for s in segs[i + 1:] if s.role == "work" and (s.total >= 60 or s.kind == "ramp") and s.note not in NOT_COUNTED]
    ids = {s.block for s in later if s.block >= 0}
    return (len(ids), "block") if len(ids) >= 2 else (len(later), "effort")


def _works_after(segs, i) -> int:
    """Work segments (>= 1 min) still to come after segment i."""
    return sum(1 for s in segs[i + 1:] if s.role == "work" and (s.total >= 60 or s.kind == "ramp") and s.note not in NOT_COUNTED)


WHY_ARCH = {"over_under": "why_over_under", "pyramid": "why_pyramid", "ladder": "why_ladder",
            "power_ladder": "why_ladder", "micro_intervals": "why_micro", "surge_in_tempo": "why_surges",
            "endurance_with_bursts": "why_surges", "attack_hold": "why_attacks",
            "sst_over_under": "why_sst", "ramps": "why_ramps", "mixed_rounds": "why_rounds"}


def _why_key(rng, w: Workout) -> str:
    """Purpose of the session: the archetype's, a cadence one when cadence is set, else the type's."""
    if w.archetype in WHY_ARCH and not (w.archetype == "endurance_with_bursts" and w.target_type == "tempo"):
        return WHY_ARCH[w.archetype]
    if any(s.cad for s in w.segs if s.role == "work") and rng.random() < 0.5:
        return "why_cadence"
    k = "why_" + w.target_type
    return k if k in T else "why_mixed"


def _zone_why(p: float) -> str:
    z = zone_of(p)
    return {1: "why_recovery", 2: "why_endurance", 3: "why_tempo", 4: "why_threshold", 5: "why_vo2"}.get(z, "why_anaerobic")


def _tech_key(cad: Optional[int]) -> str:
    return "tech_high" if cad and cad >= 100 else ("tech_low" if cad and cad <= 70 else "tech_free")


def _preview(rng, U: set, segs, i, nw) -> str:
    """'Next up' line; when the same text was already used (identical blocks), say how many are left."""
    m = _pick(rng, U, "preview", what=_describe(nw))
    if m is None:
        k = _works_after(segs, i) - 1
        m = (_msg(rng, U, "preview_more", what=_describe(nw), k=k) if k > 0
             else _msg(rng, U, "preview_final", what=_describe(nw)))
    return m


def _place(rng, w: Workout, U: set) -> List[List[Tuple[int, str, int]]]:
    segs = w.segs
    ev: List[List[Tuple[int, str, int]]] = [[] for _ in segs]

    def nxt_work(i):
        for s in segs[i + 1:]:
            if s.role in ("work", "freeride", "activation"):
                return s
            if s.role == "cooldown":
                return None
        return None

    act_done = False
    primer_started = False
    for i, s in enumerate(segs):
        e = ev[i]
        L = s.total
        if s.role == "warmup":
            e.append((0, _msg(rng, U, "welcome", name=w.name), 1))
            if L >= 30:
                e.append((10, _msg(rng, U, "overview", summary=w.summary), 1))
            if L >= 240:                                   # why today's session (stage 3)
                e.append((int(L * 0.45) // 5 * 5, _msg(rng, U, _why_key(rng, w)), 2))
            if L >= 90:
                e.append((L - 30, _msg(rng, U, "wu_end"), 2))
        elif s.role == "cooldown":
            e.append((0, _msg(rng, U, "cool"), 1))
            if L >= 90:
                e.append((L - 30, _msg(rng, U, "cool_end"), 2))
        elif s.role == "activation":
            if not act_done:
                e.append((0, _msg(rng, U, "activation"), 2))
                act_done = True
        elif s.role == "primer":
            hard = s.on_p if s.kind == "intervals" else (s.p or 0)
            if hard >= 0.76:
                if not primer_started:
                    e.append((0, _msg(rng, U, "primer", desc=w.primer or "short efforts"), 1))
                    primer_started = True
                else:
                    e.append((0, _msg(rng, U, "primer_step", pct=pct(hard)), 2))
        elif s.role == "filler" and i > 0 and segs[i - 1].role == "primer":
            e.append((0, _msg(rng, U, "primer_done"), 1))
            nw = nxt_work(i)
            if nw is not None and L >= 25:
                e.append((L - 15, _preview(rng, U, segs, i, nw), 2))
        elif s.role == "finish":
            e.append((0, _msg(rng, U, "finish", dur=fmt_dur(L), pct=pct(s.p)), 1))
            if L >= 600:
                e.append((L - 60, _msg(rng, U, "one_min", which="the finish", pct=pct(s.p)), 2))
        elif s.role == "freeride":
            note = s.note or "ride by feel"
            e.append((0, _msg(rng, U, "freeride", dur=fmt_dur(L), note=note, Note=note[:1].upper() + note[1:]), 1))
        elif s.role in ("rest", "filler"):
            nw = nxt_work(i)
            if s.role == "filler" and L >= 120 and s.p is not None:
                e.append((0, _msg(rng, U, "filler", pct=pct(s.p)), 2))
            elif s.note == "round-gap":
                e.append((0, _msg(rng, U, "round_gap", reps=nw.reps, on=nw.on, i=s.rep_i, t=_human(L)), 2))
            elif s.role == "rest" and L >= 40:
                k, u = _blocks_after(segs, i)
                if k >= 2:
                    e.append((0, _msg(rng, U, "rest_blocks", t=_human(L), k=k, u=u), 3))
                elif k == 1:
                    e.append((0, _msg(rng, U, "rest_last", t=_human(L), u=u), 3))
                else:
                    e.append((0, _msg(rng, U, "rest_plain"), 3))
            if nw is not None and L >= 25:
                e.append((L - 15, _preview(rng, U, segs, i, nw), 2))
        elif s.role == "work" and s.kind == "steady":
            kw = dict(label=s.label or "Effort", pct=pct(s.p), dur=fmt_dur(L), cad=_cad(s.cad))
            if s.note == "under":
                e.append((0, _msg(rng, U, "ou_start", under=pct(s.p), over=pct(segs[i + 1].on_p), i=s.rep_i, n=s.rep_n), 1))
            elif s.note == "cad-first":
                tot = s.group_dur
                key = "cad_first_last" if s.rep_i == s.rep_n else "cad_first"
                e.append((0, _msg(rng, U, key, i=s.rep_i, n=s.rep_n, pct=pct(s.p), total=fmt_dur(tot), c=s.cad), 1))
                continue
            elif s.note in CAD_SHIFT:
                key = "cad_up" if s.note == "cad-up" else ("cad_down_low" if s.cad and s.cad <= 70 else "cad_down")
                m = _pick(rng, U, key, pct=pct(s.p), dur=fmt_dur(L), c=s.cad)
                if m is None:   # long blocks: numbered shifts instead of repeating a line
                    a = i
                    while segs[a].note != "cad-first":
                        a -= 1
                    b = a + 1
                    while b < len(segs) and segs[b].note in CAD_SHIFT:
                        b += 1
                    m = _msg(rng, U, "cad_shift_n", i=s.rep_i, j=i - a, m=b - a - 1, c=s.cad, dur=fmt_dur(L), pct=pct(s.p))
                e.append((0, m, 1))
                continue
            elif s.note == "sst-first":
                key = "sst_first" if s.rep_n > 1 else "sst_first_one"
                e.append((0, _msg(rng, U, key, i=s.rep_i, n=s.rep_n, pct=pct(s.p), other=pct(segs[i + 1].p),
                                  total=fmt_dur(s.group_dur)), 1))
                continue
            elif s.note in SST_SHIFT:
                a = b = i
                while segs[a].note != "sst-first":
                    a -= 1
                while b + 1 < len(segs) and segs[b + 1].note in SST_SHIFT:
                    b += 1
                key = "sst_last" if i == b else s.note.replace("-", "_")
                skw = dict(i=s.rep_i, j=i - a, m=b - a, pct=pct(s.p), dur=fmt_dur(L))
                m = _pick(rng, U, key, **skw)
                if m is None:   # long blocks: numbered changes instead of repeating a line
                    m = _msg(rng, U, key if key == "sst_last" else key + "_n", **skw)
                e.append((0, m, 1 if L >= 120 or i == b else 2))
                continue
            elif s.note == "surge-base":
                e.append((0, _msg(rng, U, "surge_base", base=pct(s.p), i=s.rep_i, n=s.rep_n), 1))
            elif s.note in ("attack-open", "attack-late", "hold-open", "hold-late"):
                key = {"attack-open": "atk_open", "attack-late": "atk_late", "hold-open": "atk_hold",
                       "hold-late": "atk_late_hold"}[s.note]
                if s.rep_i == s.rep_n and s.note != "hold-open":
                    key += "_last"
                akw = dict(i=s.rep_i, n=s.rep_n, pct=pct(s.p), dur=fmt_dur(L))
                m = _pick(rng, U, key, **akw)
                if m is None:
                    m = _msg(rng, U, "atk_hold_n" if key == "atk_hold" else key, **akw)
                e.append((0, m, 1))
                if s.note == "hold-late":
                    e.append((L - 15, _msg(rng, U, "atk_soon", i=s.rep_i, n=s.rep_n), 1))
            elif s.note == "round-hold":
                e.append((0, _msg(rng, U, "round_hold_last" if s.rep_i == s.rep_n else "round_hold",
                                  i=s.rep_i, n=s.rep_n, pct=pct(s.p), dur=fmt_dur(L)), 1))
            elif s.rep_n > 1 and s.rep_i == s.rep_n:
                e.append((0, _msg(rng, U, "last_rep", **kw), 1))
            elif s.rep_n > 1:
                e.append((0, _msg(rng, U, "rep", i=s.rep_i, n=s.rep_n, **kw), 1))
            else:
                k = _works_after(segs, i)
                m = _pick(rng, U, "work", **kw)
                if m is None:
                    m = _msg(rng, U, "work_more", k=k, **kw) if k else _msg(rng, U, "work_final", **kw)
                e.append((0, m, 1))
            which = f"rep {s.rep_i}" if s.rep_n > 1 else "this block"
            # countdowns matter in hard blocks; in easy aerobic blocks they are optional,
            # leaving room for technique / motivation / purpose
            easy = s.p is not None and s.p < 0.76
            if L >= 240 and not (easy and rng.random() < 0.6) and not (L < 600 and rng.random() < 0.4):
                e.append((L // 2, _msg(rng, U, "half", which=which, left=_human(L - L // 2), pct=pct(s.p)), 3))
            if L >= 300 and not (easy and rng.random() < 0.6):
                m = _pick(rng, U, "one_min", which=which, pct=pct(s.p))
                if m is None:
                    k = _works_after(segs, i)
                    m = _msg(rng, U, "one_min_more", k=k) if k else _msg(rng, U, "one_min_final", pct=pct(s.p))
                e.append((L - 60, m, 2))
        elif s.role == "work" and s.kind == "ramp":
            a = b = i
            while segs[a].note != "ramp-first":
                a -= 1
            while b + 1 < len(segs) and segs[b + 1].note in RAMP_MORE:
                b += 1
            rkw = dict(i=s.rep_i, n=s.rep_n, j=i - a + 1, m=b - a + 1, a=pct(s.lo), b=pct(s.hi), dur=fmt_dur(L))
            if s.note == "ramp-first":
                m = _msg(rng, U, "ramp_first_last" if s.rep_i == s.rep_n > 1 else "ramp_first", **rkw)
            else:
                key = s.note.replace("-", "_")
                m = _pick(rng, U, key, **rkw) or _msg(rng, U, key + "_n", **rkw)
            e.append((0, m, 1))
            if s.hi > s.lo and L >= 180:
                e.append((L // 2, _msg(rng, U, "ramp_half", i=s.rep_i, mid=pct((s.lo + s.hi) / 2), left=_human(L - L // 2)), 3))
                top = _pick(rng, U, "ramp_top", i=s.rep_i, b=pct(s.hi))
                if top:                                    # at most one per wording in a workout
                    e.append((L - 30, top, 2))
        elif s.kind == "intervals":
            per = s.on + s.off
            if s.note in ("ou", "surge", "pickup"):
                key, last = {"ou": ("ou_over", "ou_last"), "surge": ("surge", "surge_last"),
                             "pickup": ("pickup", "pickup_last")}[s.note]
                kw = dict(over=pct(s.on_p), on=s.on, n=s.reps)
                e.append((0, _msg(rng, U, key, k=1, **kw), 2))
                if s.reps >= 3:
                    e.append(((s.reps - 1) * per, _msg(rng, U, last), 2))
                    e.append(((s.reps // 2) * per, _msg(rng, U, key, k=s.reps // 2 + 1, **kw), 3))
                if s.note != "ou" and s.off >= 120:   # sparse stimuli in steady riding: call each one
                    for r in range(1, s.reps - 1):
                        e.append((r * per, _msg(rng, U, key, k=r + 1, **kw), 3))
                        if r % 2 == 0:
                            e.append((r * per + s.on, _msg(rng, U, "settle", base=pct(s.off_p),
                                                           left=s.reps - r - 1), 3))
            elif s.on <= 30 or s.note in ROUND_REPS:  # T7: micro / sprints — set start, middle, last only
                kw = dict(reps=s.reps, on=s.on, off=s.off, pct=pct(s.on_p), cad=_cad(s.cad))
                if s.rep_n > 1:
                    e.append((0, _msg(rng, U, "set_start", si=s.rep_i, sn=s.rep_n, **kw), 1))
                else:
                    e.append((0, _msg(rng, U, "set_start1", **kw), 1))
                if s.reps >= 6:
                    e.append(((s.reps // 2) * per, _msg(rng, U, "set_half", k=s.reps // 2, r=s.reps - s.reps // 2), 3))
                if s.reps >= 3:
                    e.append(((s.reps - 1) * per, _msg(rng, U, "round_reps_last", i=s.rep_i)
                              if s.note == "round-reps-open" else _msg(rng, U, "set_last_n", si=s.rep_i, sn=s.rep_n)
                              if s.rep_n > 1 else _msg(rng, U, "set_last"), 2))
            else:
                for r in range(s.reps):
                    kw = dict(label=s.label, pct=pct(s.on_p), dur=fmt_dur(s.on), cad=_cad(s.cad))
                    if r == s.reps - 1 and s.reps > 1:
                        e.append((r * per, _msg(rng, U, "last_rep", **kw), 1))
                    else:
                        e.append((r * per, _msg(rng, U, "rep", i=r + 1, n=s.reps, **kw), 1))
                    if s.on >= 240:
                        e.append((r * per + s.on // 2, _msg(rng, U, "half", which=f"rep {r + 1}",
                                                           left=_human(s.on - s.on // 2), pct=pct(s.on_p)), 3))
                    if s.off >= 20:
                        if r == s.reps - 1:
                            m = _msg(rng, U, "recover_done")
                        elif r == s.reps - 2:
                            m = _msg(rng, U, "recover_last", t=_human(s.off))
                        else:
                            m = _msg(rng, U, "recover_next", i=r + 2, n=s.reps, k=s.reps - r - 1, t=_human(s.off))
                        e.append((r * per + s.on, m, 3))
    return ev


def _clean(ev: List[Tuple[int, str, int]], length: int) -> List[Tuple[int, str, int]]:
    """T2/T3: offsets inside the element, >=10 s apart (higher priority wins)."""
    ev = sorted((e for e in ev if 0 <= e[0] < length), key=lambda e: (e[0], e[2]))
    out: List[Tuple[int, str, int]] = []
    for e in ev:
        if out and e[0] - out[-1][0] < MIN_GAP:
            if e[2] < out[-1][2]:
                out[-1] = e
            continue
        out.append(e)
    return out


CARE_EVERY = 2400     # Q1: body-care reminders, at most one of each kind per 40 min (min 1 per workout)
DRINK_MIN_WO = 2700   # drink reminders only in workouts of >= 45 min, after the first 15 min,
DRINK_FIRST = 900     # and >= 20 min apart
DRINK_GAP = 1200


def _next_work(segs, i):
    """(segment index, seg) of the next work/free-ride segment after i, before the cooldown."""
    for j in range(i + 1, len(segs)):
        if segs[j].role in ("work", "freeride"):
            return j, segs[j]
        if segs[j].role == "cooldown":
            break
    return None, None


def _fill(rng, w: Workout, i: int, off: int, U: set, care: dict, starts: List[int]) -> Optional[str]:
    """A message for a quiet stretch at `off` s into segment i, chosen by context:
    progress (segment / session), what is coming, how it should feel, or rationed body care."""
    s = w.segs[i]
    L = s.total
    f = off / L
    at = starts[i] + off
    wo = dict(done=int(round(100.0 * at / w.total)), wo_el=_human(at), wo_left=_human(w.total - at))
    cats: List[Tuple[str, float]]
    if s.kind == "steady" and s.p is not None:
        which = "this part" if s.note.startswith("sst-") else f"rep {s.rep_i}" if s.rep_n > 1 else "this block"
        seg = dict(el=_human(off), left=_human(L - off), pct=pct(s.p), which=which)
        prog = "prog_early" if f < 0.35 else ("prog_mid" if f < 0.65 else "prog_late")
        z = zone_of(s.p)
        feel = "feel_z1" if z <= 1 else ("feel_z2" if z == 2 else ("feel_z3" if z == 3 else "feel_z4"))
        fallback = [prog, "prog_late" if prog != "prog_late" else "prog_mid", "prog_wo"]
        seg["cad"] = s.cad
        why, tech = _zone_why(s.p), _tech_key(s.cad)
        mind = "mind_hard" if z >= 3 else "mind_easy"
        # message kinds and weights by position in the segment (half / one-minute lines already add progress)
        if f < 0.35:
            cats = [(feel, 3), (why, 2), (tech, 1.5), (prog, 1), ("ahead", 1), ("care", 1)]
        elif f < 0.65:
            cats = [(tech, 2.5), (why, 1.5), (mind, 1.5), ("care", 1.5), (prog, 1), ("ahead", 1), ("prog_wo", 0.5)]
        else:
            cats = [(mind, 3), (prog, 1.5), ("ahead", 1.5), (tech, 1), ("prog_wo", 0.5), ("care", 0.5)]
    elif s.kind == "ramp":
        now = s.lo + (s.hi - s.lo) * f
        seg = {}
        fallback = ["prog_wo"]
        cats = [("mind_hard" if zone_of(now) >= 3 else "mind_easy", 2), (_zone_why(now), 1.5), ("care", 1), ("prog_wo", 1)]
    elif s.kind == "intervals":
        per = s.on + s.off
        k = min(s.reps, off // per + 1)
        seg = dict(k=k, n=s.reps, d=k - 1, r=s.reps - k + 1)
        fallback = ["set_prog", "prog_wo"] if k >= 2 else ["prog_wo"]
        seg["cad"] = s.cad
        cats = ([("set_prog", 2), ("mind_set", 1.5), (_tech_key(s.cad), 1), ("prog_wo", 1), ("care", 1)]
                if k >= 2 else [("prog_wo", 1), (_tech_key(s.cad), 1), ("care", 1)])
    else:
        seg = {}
        fallback = ["prog_wo"]
        cats = [("prog_wo", 2), ("care", 1)]
    order = []
    pool = list(cats)
    while pool:                                    # weighted order without replacement
        c = rng.choices(pool, weights=[x[1] for x in pool])[0]
        order.append(c[0])
        pool.remove(c)
    # no two filled messages of one kind next to each other in time within a segment
    placed = care.setdefault("cats", {}).setdefault(i, [])
    before = max((x for x in placed if x[0] < off), default=None)
    after = min((x for x in placed if x[0] > off), default=None)
    near = {x[1] for x in (before, after) if x}
    order = [c for c in order if c.split("_")[0] not in near] or order
    for c in order:
        if c == "ahead":
            j, nw = _next_work(w.segs, i)
            # only when what comes is clearly harder ("save your legs" must be true)
            if (nw is None or s.p is None or s.p >= 0.76 or nw.max_power() < max(0.76, s.p + 0.08)
                    or starts[j] - at < 300):           # the preview just before covers the last minutes
                continue
            m = _pick(rng, U, "ahead", t=_human(starts[j] - at), what=_describe(nw))
        elif c == "care":
            m = None
            drink_ok = (w.total >= DRINK_MIN_WO and at >= DRINK_FIRST
                        and at - care.get("drink_at", -DRINK_GAP) >= DRINK_GAP)
            body_ok = care.get("body", 0) < max(1, w.total // CARE_EVERY)
            for kind in (["drink", "body"] if rng.random() < 0.5 else ["body", "drink"]):
                if kind == "drink" and drink_ok:
                    m = _pick(rng, U, "care_drink")
                    if m:
                        care["drink_at"] = at
                elif kind == "body" and body_ok:
                    m = _pick(rng, U, "care_body")
                    if m:
                        care["body"] = care.get("body", 0) + 1
                if m:
                    break
        elif c == "prog_wo":                     # session progress: >= 15 min apart
            if at < 300 or w.total - at < 300 or any(abs(at - x) < 900 for x in care.get("wo_at", [])):
                continue
            m = _pick(rng, U, "prog_wo", **wo)
            if m:
                care.setdefault("wo_at", []).append(at)
        else:
            m = _pick(rng, U, c, **seg)
        if m:
            placed.append((off, c.split("_")[0]))
            return m
    # last resort (keeps T1): progress of this segment, then of the session, then body care
    for key in fallback:
        m = _pick(rng, U, key, **(wo if key == "prog_wo" else seg))
        if m:
            return m
    return _pick(rng, U, "care_body") or _pick(rng, U, "care_drink")


def add_coaching(rng, w: Workout) -> None:
    U: set = set()
    ev = _place(rng, w, U)
    ev = [_clean(e, s.total) for e, s in zip(ev, w.segs)]
    # Q2: an optional (priority 3) message never repeats within a workout
    seen = set()
    for e in ev:
        keep = []
        for x in e:
            if x[2] == 3 and x[1] in seen:
                continue
            seen.add(x[1])
            keep.append(x)
        e[:] = keep
    hours = w.total / 3600.0
    max_n = int(math.floor(RATE_MAX * hours))
    min_n = int(math.ceil(RATE_FILL * hours))
    count = sum(len(e) for e in ev)
    for prio in (3, 2):
        while count > max_n:
            cands = [(i, j) for i, e in enumerate(ev) for j, x in enumerate(e) if x[2] == prio]
            if not cands:
                break
            i, j = rng.choice(cands)
            del ev[i][j]
            count -= 1
    # too sparse (below the T1 floor): fill the middle of the largest silent stretch of a
    # steady segment (>= 2 min of silence, so >= 1 min to either neighbour) with a context message
    starts, t = [], 0
    for s in w.segs:
        starts.append(t)
        t += s.total
    care: dict = {}
    blocked = set()
    while count < min_n:
        placed = False
        # pass 1: steady segments with >= 2 min of silence; pass 2 (e.g. short
        # all-interval sessions): any non-free-ride element with >= 40 s of silence
        for kinds, min_gap in (({"steady"}, 120), ({"steady", "ramp", "intervals", "warmup", "cooldown"}, 40)):
            gaps = []
            for i, s in enumerate(w.segs):
                if s.kind not in kinds:
                    continue
                marks = sorted(set([0] + [o for o, _, _ in ev[i]] + [s.total]))
                for a, b in zip(marks, marks[1:]):
                    if b - a >= min_gap and (i, a + (b - a) // 2) not in blocked:
                        gaps.append((b - a, i, a + (b - a) // 2))
            for _, i, off in sorted(gaps, reverse=True):
                msg = _fill(rng, w, i, off, U, care, starts)
                if msg is None:
                    blocked.add((i, off))
                    continue
                ev[i].append((off, msg, 3))
                ev[i].sort(key=lambda e: e[0])
                count += 1
                placed = True
                break
            if placed:
                break
        if not placed:
            break
    for s, e in zip(w.segs, ev):
        s.events = [(o, m) for o, m, _ in e]


# --------------------------------------------------------------------------- quality metrics (Q1–Q4)
GENERIC = frozenset(T["care_body"] + T["care_drink"])   # body-care reminders (Q1)
_DIGIT = __import__("re").compile(r"\d")


def stats(w: Workout) -> dict:
    """Per-workout coaching metrics for the report (and, from stage 2, the tests):
    generic: body-care reminders; max_same: most repeats of one message; digits: messages with a
    number; steady_mid / steady_min: messages >= 20 s into steady segments of >= 5 min, and their
    total minutes (density per 10 min = 10 * steady_mid / steady_min)."""
    msgs = [m for s in w.segs for _, m in s.events]
    from collections import Counter
    c = Counter(msgs)
    mid = mins = 0
    for s in w.segs:
        if s.kind == "steady" and s.total >= 300:
            mins += s.total / 60.0
            mid += sum(1 for o, _ in s.events if o >= 20)
    return dict(total=len(msgs), generic=sum(1 for m in msgs if m in GENERIC),
                max_same=max(c.values()) if c else 0, digits=sum(1 for m in msgs if _DIGIT.search(m)),
                steady_mid=mid, steady_min=mins)
