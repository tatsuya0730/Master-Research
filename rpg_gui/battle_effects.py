"""Procedural pixel-style battle effects; no changes to combat rules or art."""
import math

BREATH_IMPACT = .62


def impact_phase(event):
    return BREATH_IMPACT if event.get('action') == 'heavy' else .25


def breath_bursts(centers, target, progress):
    """Fixed centers; bursts grow locally, expire, and start farther along the path."""
    start = (centers['boss'][0]+105, centers['boss'][1]-24)
    end = centers[target]
    count, lifetime = 12, .28
    for n in range(count):
        t = n/(count-1)
        born = .08+(BREATH_IMPACT-.08)*t
        age = (progress-born)/lifetime
        if 0 <= age < 1:
            center = (start[0]+(end[0]-start[0])*t, start[1]+(end[1]-start[1])*t)
            radius = (14+38*t)*(.15+.85*age**.65)
            yield n, center, radius, age


def draw_breath(canvas, sx, sy, event, progress, centers):
    for hit in event['impacts']:
        for n, (x, y), radius, age in breath_bursts(centers, hit['target'], progress):
            colors = ('#ac3740', '#ff7839', '#ffe39a') if age < .65 \
                else ('#66323d', '#ba4935', '#e98b4b')
            for scale, color in zip((1, .76, .42), colors):
                r = radius*scale
                # Draw circular silhouettes on a coarse 4px grid, not smooth ovals.
                pixel = 4
                extent = math.ceil(r/pixel)
                for row in range(-extent, extent):
                    yy = (row+.5)*pixel
                    if abs(yy) >= r:
                        continue
                    half = max(1, round(math.sqrt(r*r-yy*yy)/pixel))*pixel
                    canvas.create_rectangle((x-half)*sx, (y+row*pixel)*sy,
                                            (x+half)*sx, (y+(row+1)*pixel)*sy,
                                            fill=color, outline='',
                                            tags=('battle_effect', 'effect_breath', f'breath_burst_{n}'))


def damage_font_size(amount, healing=False):
    return min(26 if healing else 36, 12 + round(math.sqrt(max(0, amount))*2.2))


def draw_charge(canvas, sx, sy, center, phase):
    x, y = center
    for n in range(10):
        angle = n*math.tau/10 + phase*.25
        radius = 65 - (phase*18+n*7) % 48
        xx, yy = x+math.cos(angle)*radius, y+math.sin(angle)*radius*.7
        canvas.create_rectangle(xx*sx, yy*sy, (xx+4)*sx, (yy+4)*sy,
                                fill='#ffb65c', outline='', tags=('battle_effect', 'effect_charge'))


def blinking_targets(event, progress):
    """Two off/on pulses after impact, with visibility restored before the end."""
    start = impact_phase(event)
    pulse = .08 if event.get('action') == 'heavy' else .17
    hidden = start <= progress < start+pulse or start+2*pulse <= progress < start+3*pulse
    return {hit['target'] for hit in event['impacts']
            if hidden and not hit['healing'] and hit['amount'] > 0}


def draw_slash(canvas, sx, sy, x, y, phase):
    """One continuous, curved blade trail with pointed ends and a white core."""
    if phase >= .85:
        return
    tip = min(1, .30+phase*1.45)
    tail = max(0, tip-.72)
    fade = min(1, (.85-phase)/.25)
    for thickness, color in ((8, '#8ddcea'), (4.5, '#fff7dc')):
        left, right = [], []
        for n in range(19):
            u = n/18
            t = tail+(tip-tail)*u
            px = x-42+84*t
            py = y+38-76*t-25*math.sin(math.pi*t)
            dx, dy = 84, -76-25*math.pi*math.cos(math.pi*t)
            length = math.hypot(dx, dy)
            width = thickness*math.sin(math.pi*u)*fade
            for points, sign in ((left, 1), (right, -1)):
                points.append((round((px-sign*dy/length*width)/2)*2,
                               round((py+sign*dx/length*width)/2)*2))
        polygon = left+right[::-1]
        canvas.create_polygon(*[v for px, py in polygon for v in (px*sx, py*sy)],
                              fill=color, outline='',
                              tags=('battle_effect', 'effect_attack', 'effect_slash'))


def draw_effects(canvas, sx, sy, event, progress, centers, guards):
    def box(x, y, w, h, color, effect):
        canvas.create_rectangle(x*sx, y*sy, (x+w)*sx, (y+h)*sy,
                                fill=color, outline='', tags=('battle_effect', effect))

    # Guard: a stepped blue shield, shown until the round resolves.
    for target in guards:
        x, y = centers[target]
        x -= 27
        points = [(x-15, y-18), (x+13, y-18), (x+13, y+5),
                  (x+9, y+5), (x+9, y+13), (x+4, y+13),
                  (x+4, y+19), (x-4, y+19), (x-4, y+13),
                  (x-10, y+13), (x-10, y+5), (x-15, y+5)]
        canvas.create_polygon(*[v for px, py in points for v in (px*sx, py*sy)],
                              fill='#284d8a', outline='#90ddff', width=2,
                              tags=('battle_effect', 'effect_guard'))
        box(x-3, y-12, 5, 24, '#d0f2ff', 'effect_guard')
        box(x-9, y-5, 17, 4, '#d0f2ff', 'effect_guard')

    if event['kind'] == 'enemy_attack' and event.get('action') == 'heavy':
        draw_breath(canvas, sx, sy, event, progress, centers)
        return
    if progress < .25:
        return
    phase = min(1, (progress-.25)/.65)
    kind = event['kind']
    action = event.get('action')
    if kind == 'charge':
        draw_charge(canvas, sx, sy, centers['boss'], progress*5)
    elif kind == 'rest':
        x, y = centers['boss']
        for n in range(4):
            box(x-32+n*20, y+30-phase*30, 5, 3, '#8cb3c0', 'effect_rest')

    for hit in event['impacts']:
        x, y = centers[hit['target']]
        if hit['healing']:
            # Recovery: three upward-moving crosses and scattered light motes.
            mp = hit.get('resource') == 'mp'
            effect = 'effect_mp' if mp else 'effect_revive' if kind == 'revive' else 'effect_heal'
            color = '#8cecff' if mp else '#ffe29a' if kind == 'revive' else '#91ffc0'
            for n, dx in enumerate((-22, 0, 22)):
                rise = ((phase + n*.24) % 1) * 58
                yy = y+28-rise
                box(x+dx-2, yy-7, 4, 15, color, effect)
                box(x+dx-7, yy-2, 15, 4, color, effect)
            for n in range(6):
                angle = n*math.pi/3 + phase
                box(x+math.cos(angle)*35, y+math.sin(angle)*26, 3, 3, color, effect)
        elif kind in ('attack', 'magic') and event['actor'] in (1, 2):
            # Same staff-impact geometry; the mage differs only in its purple palette.
            mage = event['actor'] == 1
            effect = 'effect_magic' if mage else 'effect_staff_hit'
            outer, core = ('#c8b3e6', '#eee3ff') if mage else ('#e6ceb1', '#fff0d5')
            radius = 5+phase*11
            for n in range(6):
                angle = n*math.tau/6
                box(x+math.cos(angle)*radius, y+math.sin(angle)*radius,
                    4, 4, outer, effect)
            box(x-3, y-3, 6, 6, core, effect)
        elif kind == 'enemy_attack' and action == 'sweep':
            for n in range(5):
                xx = x-70+phase*130+n*8
                yy = y-30+n*13
                for step in range(5):
                    box(xx+step*8, yy+(step-2)**2*2, 13, 3,
                        '#b9f2ff' if n%2 else '#65bbd7', 'effect_wind')
        elif kind == 'attack' and event['actor'] == 0:
            draw_slash(canvas, sx, sy, x, y, phase)
        elif phase < .8:
            # Physical attack: a moving stepped sword slash, or three red claws.
            enemy = kind == 'enemy_attack'
            for n in range(3 if enemy else 2):
                xx = x-27+n*(14 if enemy else 8)+phase*18
                yy = y+26-phase*16
                color = '#ff9980' if enemy else '#fff1c7' if n == 0 else '#e6ad61'
                for step in range(7):
                    box(xx+step*6, yy-step*6, 9, 5, color, 'effect_attack')
            box(x-3, y-3, 7, 7, '#fff8df', 'effect_attack')
