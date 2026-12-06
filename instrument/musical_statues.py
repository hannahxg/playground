"""Six camera performers following acknowledged, temporary Live music gates."""
import copy
import random
import uuid


class MusicalStatues:
    def __init__(self, music):
        if music is None:
            raise ValueError('Connect Ableton before starting Musical Statues.')
        self.music = music
        self.session = uuid.uuid4().hex
        self.phase = 'preparing'
        self.cycle = 1
        self.beats_left = 32.
        self.rng = random.Random(23)
        self.saved = {}
        self.return_phase = 'preparing'
        self.notice = ''
        self.unavailable_since = None

    def begin(self, game, paused=False):
        self.music.begin_game_music(self.session)
        for player in game.players:
            player.update(role='dancer', status='ready', action='Prepare a movement',
                          reason='Choose a route before the music begins.', found=False)
        if paused:
            self.notice = 'Ready. Resume to prepare the six performers.'

    def eligible(self, player):
        return self.phase == 'dancing' or self.phase == 'preparing' and player['decisions'] == 0

    def keepalive(self):
        self.music.keep_game_music(self.session)

    def freeze(self, game):
        if not self.saved:
            self.saved = {p['id']:copy.deepcopy(p['path']) for p in game.players}
        game._invalidate()
        for player in game.players:
            player.update(status='frozen', action='Freeze', reason='Music is muted. Hold this position and direction.')

    def pause(self, game, release=False):
        self.freeze(game)
        if release:
            self.music.end_game_music(self.session)
        else:
            self.music.command_game_music(self.session, True, play=None if self.phase == 'preparing' else True)

    def resume(self, game):
        status = self.music.game_music_status(self.session)
        # A previous gate acknowledgement can outlive released local ownership.
        # Reacquire before issuing a cue, otherwise the command is silently ignored.
        if not status['owned'] or not status['acknowledged'] or not status['connected']:
            self.music.begin_game_music(self.session)
        self.notice = ''
        self.unavailable_since = None
        if self.phase == 'preparing':
            self.restore(game)
        elif self.phase in ('waiting_dance', 'waiting_freeze'):
            self.music.command_game_music(self.session, self.phase == 'waiting_freeze')
        else:
            if self.phase != 'resuming':
                self.return_phase = 'frozen' if self.phase == 'frozen' else 'dancing'
            self.phase = 'resuming'
            self.music.command_game_music(self.session, self.return_phase == 'frozen')

    def restore(self, game):
        for player in game.players:
            player['path'] = self.saved.get(player['id'], player['path'])
            player['status'] = 'moving' if player['path'] else 'ready'
            player['action'] = 'Continue movement'
            player['reason'] = 'Continue the approved route with the music.'
        self.saved = {}

    def close(self):
        self.music.end_game_music(self.session)

    def advance(self, game, dt):
        self.keepalive()
        status = self.music.game_music_status(self.session)
        if not status['connected'] and not status['override'] and not status['error']:
            if self.unavailable_since is None:
                self.unavailable_since = game.clock()
            self.notice = 'Checking Ableton… movement and the cycle timer are held.'
            if game.clock()-self.unavailable_since < 3:
                return
        else:
            self.unavailable_since = None
            self.notice = ''
        if status['override'] or not status['connected'] or status['error']:
            self.notice = 'Music control changed. Resume to return control to the game.' if status['override'] else \
                          'Waiting for Ableton. Reconnect, then Resume.'
            self.pause(game, release=True)
            game.status = 'paused'
            return
        if self.phase in ('dancing', 'waiting_freeze', 'frozen') and not status['running'] and not status['pending']:
            self.notice = 'Music stopped in Live. Resume to continue the game.'
            self.pause(game, release=True)
            game.status = 'paused'
            return
        if self.phase == 'preparing':
            if all(p['decisions'] > 0 for p in game.players):
                self.music.command_game_music(self.session, False)
                self.phase = 'waiting_dance'
            return
        if self.phase == 'resuming':
            muted = self.return_phase == 'frozen'
            if status['acknowledged'] and status['muted'] == muted and status['running'] and not status['pending']:
                self.phase = self.return_phase
                if not muted:
                    self.restore(game)
            return
        if self.phase == 'waiting_dance':
            if status['acknowledged'] and not status['muted'] and status['running'] and not status['pending']:
                self.phase = 'dancing'
                self.beats_left = 32. if self.cycle == 1 else float(self.rng.choice((16, 32)))
                self.restore(game)
            return
        if self.phase == 'waiting_freeze':
            if status['acknowledged'] and status['muted']:
                self.freeze(game)
                self.phase = 'frozen'
                self.beats_left = float(self.rng.choice((4, 8)))
                return
        if self.phase in ('dancing', 'waiting_freeze'):
            for player in game.players:
                game._move(player, dt)
        if self.phase not in ('dancing', 'frozen'):
            return
        self.beats_left = max(0., self.beats_left-dt*status['bpm']/60)
        if self.beats_left <= 0:
            if self.phase == 'dancing':
                self.music.command_game_music(self.session, True)
                self.phase = 'waiting_freeze'
            else:
                self.cycle += 1
                self.music.command_game_music(self.session, False)
                self.phase = 'waiting_dance'

    def snapshot(self, game):
        status = self.music.game_music_status(self.session)
        return dict(phase=self.phase, round=0, cycle=self.cycle,
                    phase_remaining=round(self.beats_left*60/max(40, status['bpm']), 2),
                    found_count=0, found_order=[], outcome='',
                    prepared_players=sum(p['decisions'] > 0 for p in game.players),
                    music=status, notice=self.notice)
