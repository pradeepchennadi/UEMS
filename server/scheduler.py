"""Constraint-based examination scheduler: backtracking with forward checking + local search.

Hard constraints are domain filters and are never traded for soft preferences."""
import datetime as dt, json, itertools
from collections import defaultdict
from db import q, one, get_setting
from metrics import metrics

STRATEGIES = {
    "compact": "Fewest examination days",
    "gaps": "Longest preparation gaps",
    "balanced": "Balanced days, sessions and halls",
    "baseline": "Manual baseline (no clash checking)",
}

def minutes(t):
    h, m = map(int, t.split(":"))
    return h * 60 + m

class Problem:
    def __init__(self, c, session_id):
        self.session = s = one(c, "SELECT * FROM exam_sessions WHERE id=?", (session_id,))
        self.slots = {x["name"]: x for x in json.loads(s["slots"])}
        days = []
        d, end = dt.date.fromisoformat(s["start_date"]), dt.date.fromisoformat(s["end_date"])
        wd = set(json.loads(s["weekdays"]))
        self.holidays, self.restricted = set(json.loads(s["holidays"])), set(json.loads(s["restricted"]))
        while d <= end:
            if d.weekday() in wd and d.isoformat() not in self.holidays | self.restricted:
                days.append(d.isoformat())
            d += dt.timedelta(days=1)
        self.days = days
        self.periods = [(d, n) for d in days for n in self.slots]
        self.subjects = {r["id"]: r for r in q(c, """SELECT es.id, es.duration_min, j.code, j.name, j.semester, d.code dept, d.id dept_id FROM exam_subjects es
            JOIN subjects j ON j.id=es.subject_id JOIN departments d ON d.id=j.department_id WHERE es.session_id=?""", (session_id,))}
        self.students_of = {i: set() for i in self.subjects}
        self.type_of = {}
        for r in q(c, "SELECT ec.exam_subject_id e, ec.student_id s, ec.candidate_type t FROM exam_candidates ec JOIN exam_subjects es ON es.id=ec.exam_subject_id WHERE es.session_id=?", (session_id,)):
            self.students_of[r["e"]].add(r["s"])
            self.type_of[(r["e"], r["s"])] = r["t"]
        self.subjects_of = defaultdict(set)
        for e, ss in self.students_of.items():
            for s_ in ss:
                self.subjects_of[s_].add(e)
        self.neigh = {i: defaultdict(set) for i in self.subjects}   # conflict graph: subject -> subject -> shared students
        for s_, es in self.subjects_of.items():
            for a, b in itertools.permutations(es, 2):
                self.neigh[a][b].add(s_)
        self.capacity = one(c, "SELECT COUNT(*) n FROM hall_seats hs JOIN halls h ON h.id=hs.hall_id WHERE h.available=1 AND hs.state IN('available','accessible')")["n"]
        self.fixed, self.excluded = {}, defaultdict(set)
        for r in q(c, "SELECT * FROM exam_constraints WHERE session_id=?", (session_id,)):
            p = (r["exam_date"], r["slot"])
            if r["kind"] == "fixed":
                self.fixed[r["exam_subject_id"]] = p
            else:
                self.excluded[r["exam_subject_id"]].add(p)
        self.day_index = {d: i for i, d in enumerate(days)}
        self.ordinal = {d: dt.date.fromisoformat(d).toordinal() for d in days}

    def fits(self, e, slot):
        sl = self.slots[slot]
        return minutes(sl["end"]) - minutes(sl["start"]) >= self.subjects[e]["duration_min"]

    def overlap(self, a, b):
        x, y = self.slots[a], self.slots[b]
        return minutes(x["start"]) < minutes(y["end"]) and minutes(y["start"]) < minutes(x["end"])

    # ---------------- independent validation ----------------
    def validate(self, assign, reg=None):
        """assign: {exam_subject_id: (date, slot)} -> list of hard-constraint violations."""
        s, out = self.session, []
        def add(kind, a, b, students, date, slot, text):
            out.append(dict(type=kind, subject_a=a, subject_b=b, students=sorted(students), date=date, slot=slot, explanation=text))
        for e in self.subjects:
            if e not in assign:
                add("Unscheduled subject", e, None, [], "", "", "No date and session has been assigned.")
        for e, (d, sl) in assign.items():
            if d in self.holidays:
                add("Holiday", e, None, self.students_of[e], d, sl, f"{d} is a configured holiday.")
            elif d in self.restricted:
                add("Restricted date", e, None, self.students_of[e], d, sl, f"{d} is a restricted date.")
            elif d not in self.day_index:
                add("Outside session days", e, None, self.students_of[e], d, sl, f"{d} is not an available examination day.")
            if sl not in self.slots or not self.fits(e, sl):
                add("Duration does not fit", e, None, [], d, sl, f"{self.subjects[e]['duration_min']} minutes does not fit the {sl} session.")
            if (d, sl) in self.excluded[e] or (e in self.fixed and self.fixed[e] != (d, sl)):
                add("Special constraint", e, None, [], d, sl, "Violates a special scheduling constraint set for this subject.")
        placed = [e for e in assign if e in self.subjects]
        for a, b in itertools.combinations(placed, 2):
            shared = self.neigh[a].get(b)
            if not shared:
                continue
            (da, sa), (db_, sb) = assign[a], assign[b]
            na, nb = self.subjects[a]["code"], self.subjects[b]["code"]
            if da == db_ and (sa == sb or self.overlap(sa, sb)):
                add("Student clash", a, b, shared, da, sa, f"{len(shared)} student(s) are registered for both {na} and {nb}, so they cannot sit in overlapping sessions.")
            else:
                gap = abs((dt.date.fromisoformat(da) - dt.date.fromisoformat(db_)).days)
                if s["min_gap_days"] and gap and gap - 1 < s["min_gap_days"]:
                    add("Preparation gap", a, b, shared, db_, sb, f"{na} and {nb} leave {gap - 1} free day(s); {s['min_gap_days']} required.")
        per_day = defaultdict(list)
        for e in placed:
            for st in self.students_of[e]:
                per_day[(st, assign[e][0])].append(e)
        over = defaultdict(set)
        for (st, d), es in per_day.items():
            if len(es) > s["max_per_day"]:
                over[(d, tuple(sorted(es)))].add(st)
        for (d, es), sts in over.items():
            add("Daily limit exceeded", es[0], es[1], sts, d, assign[es[1]][1], f"{len(sts)} student(s) have {len(es)} examinations on {d}; limit is {s['max_per_day']}.")
        seats = defaultdict(int)
        for e in placed:
            seats[assign[e]] += len(self.students_of[e])
        for (d, sl), n in seats.items():
            if n > self.capacity:
                add("Hall capacity exceeded", None, None, [], d, sl, f"{n} candidates but only {self.capacity} usable seats in available halls.")
        return out

    def blockers(self, e, period, assign, load):
        """Why can subject e not go into period? (empty list = allowed)"""
        d, sl = period
        s, why = self.session, []
        if not self.fits(e, sl):
            why.append("duration does not fit")
        if period in self.excluded[e] or (e in self.fixed and self.fixed[e] != period):
            why.append("special constraint")
        if load[period] + len(self.students_of[e]) > self.capacity:
            why.append("hall capacity")
        day_count = defaultdict(int)
        for o, shared in self.neigh[e].items():
            if o not in assign:
                continue
            do, so = assign[o]
            if do == d:
                if so == sl or self.overlap(so, sl):
                    why.append(f"clash with {self.subjects[o]['code']} ({len(shared)} shared)")
                else:
                    for st in shared:
                        day_count[st] += 1
            elif s["min_gap_days"] and abs(self.ordinal[do] - self.ordinal[d]) - 1 < s["min_gap_days"]:
                why.append(f"preparation gap with {self.subjects[o]['code']}")
        if day_count and max(day_count.values()) + 1 > s["max_per_day"]:
            why.append("daily examination limit")
        return why

    def penalty(self, e, p, assign, load, day_load, strategy):
        d, sl = p
        i = self.day_index[d]
        gap = 0.0
        for o, shared in self.neigh[e].items():
            if o in assign:
                dist = abs(self.day_index[assign[o][0]] - i)
                gap += len(shared) * (3 if dist == 0 else 1.5 if dist == 1 else 0.4 if dist == 2 else 0)
        dept = sum(1 for o, pp in assign.items() if pp[0] == d and o != e and self.subjects[o]["dept"] == self.subjects[e]["dept"] and self.subjects[o]["semester"] == self.subjects[e]["semester"])
        bal = day_load[d] / max(1, self.capacity) * 40 + load[p] / max(1, self.capacity) * 20
        if strategy == "compact":
            return i * 1000 + gap * 0.5 + bal + dept * 5
        if strategy == "gaps":
            return gap * 10 + bal + dept * 20 + i * 0.1
        return gap * 2 + bal * 4 + dept * 15 + i * 1.5

    def search(self, days, strategy, limit=6000):
        periods = [p for p in self.periods if p[0] in days]
        assign, load, day_load = {}, defaultdict(int), defaultdict(int)
        best = {}
        nodes = 0
        def place(e, p, sign):
            load[p] += sign * len(self.students_of[e])
            day_load[p[0]] += sign * len(self.students_of[e])
        def rec():
            nonlocal nodes, best
            if len(assign) > len(best):
                best = dict(assign)
            if len(assign) == len(self.subjects):
                return True
            nodes += 1
            if nodes > limit:
                return False
            pick = None
            for e in self.subjects:           # most constrained variable first (DSATUR)
                if e in assign:
                    continue
                dom = [p for p in periods if not self.blockers(e, p, assign, load)]
                key = (len(dom), -len(self.neigh[e]), -len(self.students_of[e]), e)
                if pick is None or key < pick[0]:
                    pick = (key, e, dom)
                if not dom:
                    break
            _, e, dom = pick
            dom.sort(key=lambda p: self.penalty(e, p, assign, load, day_load, strategy))
            for p in dom[:6]:
                assign[e] = p
                place(e, p, 1)
                if rec():
                    return True
                place(e, p, -1)
                del assign[e]
                if nodes > limit:
                    return False
            return False
        ok = rec()
        return ok, (dict(assign) if ok else best)

    def improve(self, assign, strategy, rounds=2):
        load, day_load = defaultdict(int), defaultdict(int)
        for e, p in assign.items():
            load[p] += len(self.students_of[e]); day_load[p[0]] += len(self.students_of[e])
        used = {p[0] for p in assign.values()}
        periods = [p for p in self.periods if strategy != "compact" or p[0] in used]
        for _ in range(rounds):
            for e in list(assign):
                n = len(self.students_of[e])
                old = assign.pop(e); load[old] -= n; day_load[old[0]] -= n
                options = [p for p in periods if not self.blockers(e, p, assign, load)]
                new = min(options, key=lambda p: self.penalty(e, p, assign, load, day_load, strategy), default=old)
                assign[e] = new; load[new] += n; day_load[new[0]] += n
        return assign

    def baseline(self):
        """How a timetable is often drafted by hand: n-th paper of every semester on day n."""
        order = defaultdict(list)
        for e, s in self.subjects.items():
            order[(s["dept"], s["semester"])].append((s["code"], e))
        assign = {}
        first = next(iter(self.slots))
        for lst in order.values():
            for i, (_, e) in enumerate(sorted(lst)):
                assign[e] = (self.days[i % len(self.days)], first)
        return assign

    def solve(self, strategy):
        if not self.days:
            return {}, ["No available examination days in the selected date range."]
        if strategy == "baseline":
            return self.baseline(), []
        best = {}
        if strategy == "compact":
            for k in range(1, len(self.days) + 1):
                if k * len(self.slots) * self.capacity < sum(map(len, self.students_of.values())):
                    continue
                ok, a = self.search(set(self.days[:k]), strategy, 600 if k < len(self.days) else 6000)
                if ok:
                    return self.improve(a, strategy), []
                best = a if len(a) > len(best) else best
        else:
            ok, a = self.search(set(self.days), strategy)
            if ok:
                return self.improve(a, strategy), []
            ok, a2 = self.search(set(self.days), "compact")
            if ok:
                return self.improve(a2, strategy), []
            best = a if len(a) > len(a2) else a2
        load = defaultdict(int)
        for e, p in best.items():
            load[p] += len(self.students_of[e])
        notes = []
        for e in self.subjects:
            if e in best:
                continue
            reasons = defaultdict(int)
            for p in self.periods:
                for w in self.blockers(e, p, best, load):
                    reasons[w.split(" (")[0]] += 1
            top = ", ".join(f"{k} ({v} sessions)" for k, v in sorted(reasons.items(), key=lambda x: -x[1])[:4])
            notes.append(f"{self.subjects[e]['code']} could not be placed. Blocked by: {top or 'no sessions available'}. Try extending the end date, adding a session or hall, or reducing the preparation gap.")
        return best, notes

    def suggestions(self, e, assign, n=4):
        others = {k: v for k, v in assign.items() if k != e}
        load = defaultdict(int)
        for k, p in others.items():
            load[p] += len(self.students_of[k])
        ok = [p for p in self.periods if p != assign.get(e) and not self.blockers(e, p, others, load)]
        return [f"{d} {s}" for d, s in ok[:n]]

    def stats(self, assign, notes=()):
        violations = self.validate(assign)
        days = sorted({p[0] for p in assign.values()})
        sessions = sorted(set(assign.values()))
        gaps = []
        for st, es in self.subjects_of.items():
            ds = sorted(dt.date.fromisoformat(assign[e][0]) for e in es if e in assign)
            gaps += [max(0, (b - a).days - 1) for a, b in zip(ds, ds[1:])]
        seats = sum(len(self.students_of[e]) for e in assign)
        util = round(seats * 100 / (len(sessions) * self.capacity), 1) if sessions and self.capacity else 0
        per_slot = {n: sum(1 for p in assign.values() if p[1] == n) for n in self.slots}
        clash_students = {s for v in violations if v["type"] == "Student clash" for s in v["students"]}
        avg = round(sum(gaps) / len(gaps), 2) if gaps else 0
        tight = sum(1 for g in gaps if g == 0)
        quality = 100 - min(100, len(violations) * 12) if violations else max(0, round(100 - len(days) * 1.5 - (tight * 40 / max(1, len(gaps))) + min(avg, 3) * 4))
        return dict(days=len(days), sessions=len(sessions), average_gap=avg, back_to_back=tight, utilisation=util, violations=len(violations),
                    clash_students=len(clash_students), per_slot=per_slot, quality=min(100, quality), notes=list(notes))
