"""Round rules for visual hide-and-seek, sharing the camera game's navigation."""
import numpy as np

HIDE_SECONDS = 30.
SEEK_SECONDS = 180.
RESULT_SECONDS = 5.
CONFIRM_SECONDS = 1.


class HideSeekRules:
    def __init__(self, world, spawns):
        self.world = world
        self.spawns = [world.point(cell) for cell in spawns]
        self.covers = [self._cover_positions(base) for base in self.spawns]
        if any(len(cover) < 5 for cover in self.covers):
            raise ValueError('Not enough reachable hiding cover. Add larger fragments or rearrange the collage.')
        self.round = 0
        self.phase = 'hiding'
        self.phase_elapsed = 0.
        self.confirming = {}
        self.found_order = []
        self.outcome = ''

    def _cover_positions(self, base):
        candidates = self.world.spawns
        if len(candidates) > 768:
            candidates = candidates[np.linspace(0, len(candidates)-1, 768, dtype=int)]
        covers = []
        for cell in candidates:
            point = self.world.point(cell)
            distance = np.linalg.norm(point-base)/self.world.cell
            if not 5 <= distance <= 32:
                continue
            if covers and min(np.linalg.norm(point-other) for other in covers) < self.world.cell*2:
                continue
            if not self.world.clear(base, point, sight=True):
                covers.append(point)
                if len(covers) == 24:
                    break
        return covers

    def begin(self, game):
        game._invalidate()
        self.round += 1
        self.phase = 'hiding'
        self.phase_elapsed = 0.
        self.confirming.clear()
        self.found_order.clear()
        self.outcome = ''
        self.seeker_index = (self.round-1) % 6
        self.base = self.spawns[self.seeker_index].copy()
        for index, player in enumerate(game.players):
            position = self.spawns[index].copy()
            aim = self.spawns[(index+1) % 6]-position
            aim /= max(np.linalg.norm(aim), 1e-8)
            player.update(position=position, direction=aim.copy(), gaze=aim.copy(),
                          role='seeker' if index == self.seeker_index else 'hider',
                          found=False, settled=False, path=[], velocity=np.zeros(3),
                          progress_position=position.copy(), progress_at=game.elapsed,
                          status='counting' if index == self.seeker_index else 'ready',
                          action='Count' if index == self.seeker_index else 'Find cover',
                          reason='Eyes closed while the others hide.' if index == self.seeker_index else
                                 'Choose cover behind a playground fragment.',
                          error='', decisions=0, latency=None, last_decision=-100.)
            player['memory'].clear()
            player['trail'].clear()
            player['trail'].append(position.tolist())
            player['blocked_goals'].clear()
        self._event(game, f"Round {self.round}: P{self.seeker_index+1} counts while five players hide.")

    def _event(self, game, text):
        game.event_serial += 1
        game.events.append(dict(id=game.event_serial, at=round(game.elapsed, 2), text=text))

    def eligible(self, player):
        if self.phase == 'hiding':
            return player['role'] == 'hider' and not player.get('settled')
        return self.phase == 'seeking' and player['role'] == 'seeker'

    def covered(self, player):
        return not self.world.clear(self.base, player['position'], sight=True)

    def hider_options(self, player):
        if player.get('settled'):
            return [], {}
        covers = self.covers[self.seeker_index]
        distances = np.linalg.norm(np.array(covers)-player['position'], axis=1)
        order = list(np.argsort(distances))
        # Offer different geometry-derived choices, without exposing any other
        # hider's position or decision to this player.
        offset = (int(player['id'][1:])+self.round) % max(1, len(order))
        chosen = list(dict.fromkeys([order[0], order[offset], order[(offset+3) % len(order)]]))
        tree = self.world.tree(player['position'])
        options, paths = [], {}
        avoid = [point for point, until in player['blocked_goals'] if until > self.game_elapsed]
        for number, index in enumerate(chosen):
            goal = covers[index]
            if distances[index] < self.world.cell*.6 or any(
                    np.linalg.norm(goal-point) < self.world.cell*3 for point in avoid):
                continue
            route = self.world.path(player['position'], goal, tree)
            if route:
                action = 'cover_'+str(number+1)
                paths[action] = route
                options.append(dict(id=action, description='Move to reachable cover behind a fragment; '+
                                    ('nearby shelter.' if number == 0 else 'an alternative hiding place.')))
        if self.covered(player):
            options.insert(0, dict(id='hide_here', description='Stay here: a fragment hides this position from the counting base.'))
        options.extend(dict(id=name, description=name.replace('_', ' '))
                       for name in ('look_left', 'look_right', 'wait'))
        return options, paths

    def search_options(self, player):
        # Potential shelters come from geometry and the public counting base,
        # never from a hidden player's actual position or chosen hiding place.
        covers = np.asarray(self.covers[self.seeker_index])
        distances = np.linalg.norm(covers-player['position'], axis=1)/self.world.cell
        trail = np.asarray(player['trail'])[-140::4]
        visited = np.min(np.linalg.norm(covers[:, None]-trail[None], axis=2), axis=1)/self.world.cell
        score = distances-np.minimum(visited, 8)*2
        tree = self.world.tree(player['position'])
        options, paths = [], {}
        for index in np.argsort(score):
            if distances[index] < 2:
                continue
            goal = covers[index]
            if any(until > self.game_elapsed and np.linalg.norm(point-goal) < self.world.cell*3
                   for point, until in player['blocked_goals']):
                continue
            route = self.world.path(player['position'], goal, tree)
            if route:
                name = 'search_shelter_'+str(len(options)+1)
                paths[name] = route
                options.append(dict(id=name, description='Check a reachable shelter behind a fragment that you have not recently inspected.'))
                if len(options) == 2:
                    break
        return options, paths

    def advance(self, game, dt):
        self.game_elapsed = game.elapsed
        self.phase_elapsed += dt
        if self.phase == 'results':
            if self.phase_elapsed >= RESULT_SECONDS:
                self.begin(game)
            return
        for player in game.players:
            if self.eligible(player):
                game._move(player, dt)
        if self.phase == 'hiding':
            if self.phase_elapsed >= HIDE_SECONDS:
                game._invalidate()
                self.phase = 'seeking'
                self.phase_elapsed = 0.
                for player in game.players:
                    player['status'] = 'ready' if player['role'] == 'seeker' else 'hidden'
                    player['action'] = 'Search' if player['role'] == 'seeker' else 'Stay hidden'
                    player['reason'] = 'Search using your own camera and memory.' if player['role'] == 'seeker' else 'Stay still until found.'
                self._event(game, 'Ready or not: the search begins.')
            return
        seeker = game.players[self.seeker_index]
        visible = set(game.visible(seeker))
        for player in game.players:
            if player['role'] != 'hider' or player.get('found'):
                continue
            key = player['id']
            self.confirming[key] = self.confirming.get(key, 0.)+dt if key in visible else 0.
            if self.confirming[key]+1e-8 >= CONFIRM_SECONDS:
                player.update(found=True, status='found', action='Found', reason='Seen continuously for one second.')
                self.found_order.append(key)
                seeker['memory'].append('Found '+key+'. Continue searching for the others.')
                self._event(game, f"{seeker['id']} found {key}. {len(self.found_order)} / 5 found.")
        if len(self.found_order) == 5 or self.phase_elapsed >= SEEK_SECONDS:
            game._invalidate()
            self.outcome = 'All five found' if len(self.found_order) == 5 else f'Time up: {5-len(self.found_order)} still hidden'
            self.phase = 'results'
            self.phase_elapsed = 0.
            self._event(game, self.outcome+'. The next seeker starts in five seconds.')

    def snapshot(self):
        duration = dict(hiding=HIDE_SECONDS, seeking=SEEK_SECONDS, results=RESULT_SECONDS)[self.phase]
        return dict(phase=self.phase, round=self.round,
                    phase_remaining=round(max(0., duration-self.phase_elapsed), 2),
                    found_count=len(self.found_order), found_order=list(self.found_order), outcome=self.outcome)
