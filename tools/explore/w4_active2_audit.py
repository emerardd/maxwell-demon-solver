"""Offline investigation of 48ceea6b; no game keys or solution database writes.

Usage: python tools/explore/w4_active2_audit.py GAME_DIR [--out REPORT.json]
The alternate model is an unverified hypothesis, never the production default.
"""
import argparse
from collections import Counter, deque
from copy import deepcopy
import json
import io
from pathlib import Path
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from mdemon import mxw, sim, solver, store
PRODUCTION_MODEL = sim.Model


class HistoricalHeldRestriction(PRODUCTION_MODEL):
    """Reproduce the rejected old guard for comparison with the corrected production model."""
    def _actuate(self, s, piston):
        extended, _ = s.pist[self.pindex[piston]]
        content = self._links(s.pos, s.holes, s.pist).get(piston)
        if (extended and content is not None and not self.bodies[content].fixed
                and self.stuck(s, content)):
            return None
        return super()._actuate(s, piston)


class EnvelopFirst(PRODUCTION_MODEL):
    """Hypothesis only: contract by moving the piston over its content first.

    Preserve the production model's fixed-group guard and preference for not pushing the
    demon. Reverse only the two contraction options within each demon policy.
    """
    def _actuate(self, s, piston):
        k, front = self.pindex[piston], self.pdir[piston]
        extended, _ = s.pist[k]
        content = self._links(s.pos, s.holes, s.pist).get(piston)
        if (not extended or content is None or content in self.pdir
                or len(self.bodies[content].cells) > 1):
            return super()._actuate(s, piston)
        moved = None
        for how in ('block', 'push'):
            if not self.stuck(s, content):
                moved = self._move(s, front, [piston], held=(content,), demon=how,
                                   envelop=(piston, content))
            if moved is None:
                moved = self._move(s, sim.OPP[front], [content], held=(piston,), demon=how)
            if moved is not None:
                break
        if moved is None:
            return None
        pos, pist, temp, demon = moved
        pist = pist[:k] + ((False, content),) + pist[k + 1:]
        temp = temp[:piston] + (sim.NEUTRAL,) + temp[piston + 1:]
        return s._replace(pos=pos, pist=pist, temp=temp, demon=demon,
                          glue=self._glue(pos, s.glue, s.holes, pist))


class KeepLargerGroup(EnvelopFirst):
    """Rejected hypothesis: prefer leaving the larger glued group stationary.

    Equal-sized groups retain production order. Size counts bodies, including transparent
    cells; it is not heat capacity. The user's step-17 game observation contradicts this
    hypothesis for 48ceea6b. Keep it here only to reproduce the historical experiment.
    """
    def _actuate(self, s, piston):
        content = self._links(s.pos, s.holes, s.pist).get(piston)
        groups = self.groups(s.glue)
        if (content is not None and
                len(groups[s.glue[content]][0]) > len(groups[s.glue[piston]][0])):
            return super()._actuate(s, piston)
        return PRODUCTION_MODEL._actuate(self, s, piston)


def invariants(model, state):
    """Geometric consistency, not a proof that the model matches the game."""
    errors = Counter()
    cells = {}
    allowed = {frozenset((p, c)) for p, (_, c) in zip(model.pistons, state.pist) if c >= 0}
    for body, pos in enumerate(state.pos):
        if pos is not None:
            for dx, dy in model.bodies[body].cells:
                cell = (pos[0] + dx, pos[1] + dy)
                cells.setdefault(cell, set()).add(body)
                if not model.inside(cell):
                    errors['out_of_grid'] += 1
    for occupants in cells.values():
        if len(occupants) > 1 and frozenset(occupants) not in allowed:
            errors['body_overlap'] += 1
    if state.demon in cells:
        errors['demon_overlap'] += 1
    for piston, (extended, content) in zip(model.pistons, state.pist):
        if content >= 0:
            if extended or state.pos[piston] != state.pos[content]:
                errors['invalid_slot'] += 1
    return errors


def raw_bfs(model, seconds=10, max_states=100_000):
    """One key per edge, exact State keys: no heuristic, folding, symmetry or deadlock prune."""
    initial = model.initial()
    previous, queue = {initial: None}, deque([initial])
    errors, expanded = Counter(), 0
    started = time.monotonic()
    status, plan = 'exhausted', None
    while queue:
        state = queue.popleft()
        expanded += 1
        errors.update(invariants(model, state))
        if model.won(state):
            reverse = []
            while previous[state] is not None:
                state, direction = previous[state]
                reverse.append(sim.DIR_NAMES[direction])
            status, plan = 'found', ''.join(reversed(reverse))
            break
        for direction in range(4):
            nxt = model.step(state, direction)
            if nxt is not None and not model.lost(nxt) and nxt not in previous:
                previous[nxt] = (state, direction)
                queue.append(nxt)
        if len(previous) > max_states:
            status = 'state_limit'
            break
        if time.monotonic() - started > seconds:
            status = 'timeout'
            break
    return dict(status=status, states=len(previous), expanded=expanded, plan=plan,
                moves=len(plan) if plan is not None else None,
                seconds=round(time.monotonic() - started, 3), invariants=dict(errors))


def crop(level):
    # Isolate the right room. Seal the corridor at original (11,7), put the start at
    # (12,7), keep the other wall face codes, and translate coordinates by (-11,-3).
    # This is an ablation fixture, not an assertion of equivalence to the original level.
    grid = [deepcopy(row[11:19]) for row in level.grid[3:9]]
    grid[4][0] = mxw.Block(3, 0xaa)
    grid[4][1] = mxw.Start()
    return mxw.Level('active2-crop', 8, 6, grid, [(6, 3)])


def compare_trace(level, plan, model_class):
    baseline, hypothesis = PRODUCTION_MODEL(level), model_class(level)
    left, right = baseline.initial(), hypothesis.initial()
    piston = baseline.occupancy(left)[(15, 6)][0]

    def summary(model, state):
        return dict(demon=state.demon, piston=state.pos[piston],
                    piston_state=state.pist[model.pindex[piston]])

    first = None
    for step, letter in enumerate(plan, 1):
        left = baseline.step(left, sim.DIR_NAMES.index(letter)) if left is not None else None
        right = hypothesis.step(right, sim.DIR_NAMES.index(letter))
        if right is None:
            raise ValueError('hypothesis witness does not replay')
        if first is None and left != right:
            first = dict(step=step, move=letter,
                         baseline=summary(baseline, left) if left is not None else None,
                         hypothesis=summary(hypothesis, right))
    return dict(first_difference=first, baseline_won=left is not None and baseline.won(left),
                hypothesis_won=hypothesis.won(right))


def check_hypothesis(levels, model_class):
    original_model = sim.Model
    failures, checked = [], 0
    try:
        sim.Model = model_class
        for lid, entry in store.load().items():
            if not entry['plans']:
                continue
            plan, info = store.best(entry)
            checked += 1
            try:
                ok = solver.replay(solver.Solver(levels), lid, store.unflatten(plan),
                                   **store.solve_kwargs(info['ctx']))[0]
            except Exception as exc:
                failures.append([lid, str(exc)])
            else:
                if not ok:
                    failures.append([lid, 'does not solve'])
        sys.path.insert(0, str(Path(store.ROOT) / 'tests'))
        from test_sim import Pistons
        result = unittest.TextTestRunner(stream=io.StringIO()).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Pistons))
        rules = dict(checked=result.testsRun,
                     failures=[test.id() for test, _ in result.failures],
                     errors=[test.id() for test, _ in result.errors])
    finally:
        sim.Model = original_model
    return dict(existing_plans=dict(checked=checked, failures=failures), piston_rules=rules)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game_dir')
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    levels, _, _ = mxw.load_world(args.game_dir)
    level = levels['48ceea6b']
    report = {'level': level.id, 'game_verified': False, 'experiments': {},
              'game_observation': {
                  'step': 17,
                  'user_report': '活塞留着原地，两个透明格向活塞那格收缩',
                  'keep_larger_group_status': 'rejected_for_this_level',
                  'production_prediction': 'supported_at_step_17',
                  'externally_held_content': 'user confirms the transparent group stays fixed while the piston can move over it',
                  'whole_plan_verified': False}}
    cases = [('historical_original', level, HistoricalHeldRestriction),
             ('original', level, sim.Model), ('right_room', crop(level), sim.Model)]
    for name, cell in (('no_upper', (4, 1)), ('no_lower', (4, 2)),
                       ('no_fixed_transparent', (6, 1))):
        variant = crop(level)
        variant.grid[cell[1]][cell[0]] = None
        cases.append((name, variant, sim.Model))
    hypotheses = [('envelop_first_hypothesis', EnvelopFirst),
                  ('keep_larger_group_hypothesis', KeepLargerGroup)]
    cases.extend((name, level, model_class) for name, model_class in hypotheses)
    for name, case, model_class in cases:
        result = raw_bfs(model_class(case))
        report['experiments'][name] = result
        print(name, json.dumps(result), flush=True)
    # Scope each temporary class substitution to this process, restoring it even on error.
    report['hypotheses'] = {}
    for name, model_class in hypotheses:
        check = check_hypothesis(levels, model_class)
        witness = report['experiments'][name]['plan']
        if witness is not None:
            check['witness_comparison'] = compare_trace(level, witness, model_class)
        report['hypotheses'][name] = check
    print(json.dumps({k: v for k, v in report.items() if k != 'experiments'}), flush=True)
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
