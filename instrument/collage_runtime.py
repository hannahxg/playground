"""Bounded-polyphony, fair sample rotation; also runs inside Live's Python host."""
import random


class CollageScore:
    capacity = 8
    target = 7

    def __init__(self):
        self.entries = {}
        self.active = {}
        self.plays = {}
        self.ready = {}
        self.clock = 0.
        self.wall = None
        self.held = False
        self.next_launch = 0.
        self.random = random.Random(41)

    def configure(self, entries, stop):
        incoming = {entry['id']:dict(entry) for entry in entries}
        for slot, cue in list(self.active.items()):
            entry = incoming.get(cue['entry']['id'])
            if not entry or entry['key'] != cue['entry']['key']:
                stop(slot)
                del self.active[slot]
            else:
                cue['entry'] = entry
        self.entries = incoming
        self.plays = {key:self.plays.get(key, 0) for key in incoming}
        self.ready = {key:self.ready.get(key, 0.) for key in incoming}

    def advance(self, now, frozen, launch, stop, finished=None):
        elapsed = max(0., now-self.wall) if self.wall is not None else 0.
        self.wall = now
        was_held = self.held
        if frozen != self.held:
            if frozen:
                for slot, cue in self.active.items():
                    offset=stop(slot)
                    if not isinstance(offset,(int,float)):
                        offset=max(0.,self.clock-cue['start'])
                    cue['offset'] = min(cue['entry']['seconds']-.001,max(0.,offset))
                    cue['start']=self.clock-cue['offset']
                    cue['end']=cue['start']+cue['entry']['seconds']
            else:
                for slot, cue in self.active.items():
                    launch(slot, cue['entry'], cue.get('offset', 0.))
            self.held = frozen
        if frozen:
            return
        self.clock += 0. if was_held else elapsed
        for slot, cue in list(self.active.items()):
            if self.clock >= cue['end']:
                # Loading a clip can lag the conductor. Let Live finish the actual
                # one-shot instead of cutting it off at a guessed wall-clock end.
                if finished is not None and not finished(slot, cue):
                    continue
                stop(slot)
                key = cue['entry']['id']
                duration = cue['entry']['seconds']
                self.ready[key] = self.clock + min(12., max(.4, duration*.4)) + self.random.uniform(.1, 1.)
                del self.active[slot]
        used = {cue['entry']['id'] for cue in self.active.values()}
        eligible = [entry for key, entry in self.entries.items()
                    if key not in used and self.ready[key] <= self.clock]
        soon = bool(self.active and min(cue['end'] for cue in self.active.values())-self.clock <= .15)
        if eligible and self.clock >= self.next_launch and (
                len(self.active) < self.target or soon and len(self.active) < self.capacity):
            entry = min(eligible, key=lambda item:(self.plays[item['id']], self.ready[item['id']], item['id']))
            slot = next(n for n in range(self.capacity) if n not in self.active)
            launch(slot, entry, 0.)
            self.active[slot] = dict(entry=entry, start=self.clock, end=self.clock+entry['seconds'], offset=0.)
            self.plays[entry['id']] += 1
            self.next_launch = self.clock+.18

    def status(self):
        return dict(clock=self.clock, frozen=self.held, active_count=0 if self.held else len(self.active),
                    ready_count=len(self.entries), max_active=self.capacity,
                    voices={str(slot):dict(id=cue['entry']['id'], key=cue['entry']['key'],
                        position=max(0., self.clock-cue['start']), seconds=cue['entry']['seconds'],
                        volume=cue['entry']['volume']) for slot,cue in self.active.items()})
