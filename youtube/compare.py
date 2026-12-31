"""Views at the same age, so old and new videos can be compared. usage: compare.py [hours ...]"""
import csv, json, os, sys
from datetime import datetime
H = os.path.dirname(os.path.abspath(__file__))
t = lambda s: datetime.fromisoformat(s.replace('Z', '+00:00'))
queue = {v['id']: v['title'] for v in json.load(open(f'{H}/queue.json'))}
name = {d['video']: queue.get(k, k) for k, d in json.load(open(f'{H}/done.json')).items()}
name.update({'BPeiOhzyUOQ': 'Try not to blink'})
data = {}
for now, vid, pub, views, likes, comments in csv.reader(open(f'{H}/history.csv')):
    data.setdefault((pub, vid), []).append(((t(now) - t(pub)).total_seconds() / 3600, int(views), int(likes), int(comments)))
ages = [float(a) for a in sys.argv[1:]] or [3, 12, 24, 48]
print('published (Rome) | ' + ' | '.join(f'{a:g}h' for a in ages) + ' | now (age h, views, likes, comments) | title')
from zoneinfo import ZoneInfo
for (pub, vid), pts in sorted(data.items()):
    pts.sort()
    def at(a):
        b = [p for p in pts if p[0] <= a]; c = [p for p in pts if p[0] >= a]
        if not b or not c: return '-'
        b, c = b[-1], c[0]
        if c[0] - b[0] > 6: return '-'
        return str(round(b[1] + (c[1] - b[1]) * ((a - b[0]) / (c[0] - b[0]) if c[0] > b[0] else 0)))
    l = pts[-1]
    print(t(pub).astimezone(ZoneInfo('Europe/Rome')).strftime('%a %d %H:%M'), '|', ' | '.join(at(a) for a in ages), '|', f'{l[0]:.0f}, {l[1]}, {l[2]}, {l[3]}', '|', name.get(vid, vid))
