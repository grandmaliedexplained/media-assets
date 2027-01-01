"""Uploads the videos in queue.json to YouTube. Standard library only; runs on GitHub Actions.

queue.json: a list of {id, file, title, description, tags, category, at, comment, hold}
  at    "2027-01-02T15:00:00+01:00" = YouTube makes it public at that moment; null = public right away
  hold  true = leave it alone for now
done.json: what was uploaded, written after each upload so nothing goes up twice.
"""
import json, os, subprocess, sys, tempfile, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
API = os.environ.get('YT_API', 'https://www.googleapis.com')
TOKEN_URL = os.environ.get('YT_TOKEN_URL', 'https://oauth2.googleapis.com/token')
RAW = os.environ.get('YT_RAW', 'https://raw.githubusercontent.com/grandmaliedexplained/media-assets/main/')
CATEGORY = {'EDUCATION': '27', 'COMEDY': '23', 'ENTERTAINMENT': '24', 'FILM_ANIMATION': '1'}
MAX_PER_RUN = 30
LATE = timedelta(hours=2)
KEYS = ('YT_CLIENT_ID', 'YT_CLIENT_SECRET', 'YT_REFRESH_TOKEN')


class Stop(Exception):
    pass


def call(url, method='GET', data=None, headers=None, timeout=300):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            return (json.loads(body) if body[:1] in (b'{', b'[') else {}), r.headers
    except urllib.error.HTTPError as e:
        raise Stop(f'{e.code} from {urllib.parse.urlsplit(url).path}: {" ".join(e.read().decode(errors="replace").split())[:900]}')


def login():
    form = {'client_id': os.environ[KEYS[0]].strip(), 'client_secret': os.environ[KEYS[1]].strip(),
            'refresh_token': os.environ[KEYS[2]].strip(), 'grant_type': 'refresh_token'}
    res, _ = call(TOKEN_URL, 'POST', urllib.parse.urlencode(form).encode())
    return {'Authorization': 'Bearer ' + res['access_token']}


def get(auth, path, **q):
    return call(f'{API}/youtube/v3/{path}?{urllib.parse.urlencode(q)}', headers=auth)[0]


def post(auth, path, body, **q):
    return call(f'{API}/youtube/v3/{path}?{urllib.parse.urlencode(q)}', 'POST', json.dumps(body).encode(),
                {**auth, 'Content-Type': 'application/json'})[0]


def channel(auth):
    items = get(auth, 'channels', part='snippet,contentDetails', mine='true').get('items')
    if not items:
        raise Stop('This Google account has no YouTube channel. Authorize again and pick the right channel.')
    return items[0]


def existing(auth, playlist):
    """title -> video id for the latest uploads, private ones included"""
    out, page = {}, None
    for _ in range(4):
        q = {'part': 'snippet', 'playlistId': playlist, 'maxResults': 50}
        if page:
            q['pageToken'] = page
        res = get(auth, 'playlistItems', **q)
        for i in res.get('items', []):
            out.setdefault(i['snippet']['title'].strip(), i['snippet']['resourceId']['videoId'])
        page = res.get('nextPageToken')
        if not page:
            break
    return out


def upload(auth, v, public_now):
    with tempfile.NamedTemporaryFile(suffix='.mp4') as f:
        for name in v['file'] if isinstance(v['file'], list) else [v['file']]:  # a list = one video split in parts
            with urllib.request.urlopen(RAW + urllib.parse.quote(name), timeout=300) as r:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
        f.flush()
        size = os.path.getsize(f.name)
        status = {'privacyStatus': 'public', 'selfDeclaredMadeForKids': False}
        if not public_now:
            at = datetime.fromisoformat(v['at']).astimezone(timezone.utc)
            status.update(privacyStatus='private', publishAt=at.strftime('%Y-%m-%dT%H:%M:%SZ'))
        meta = {'snippet': {'title': v['title'], 'description': v['description'], 'tags': v.get('tags', []),
                            'categoryId': CATEGORY[v.get('category', 'EDUCATION')], 'defaultLanguage': 'en',
                            'defaultAudioLanguage': 'en'}, 'status': status}
        _, h = call(f'{API}/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status', 'POST',
                    json.dumps(meta).encode(), {**auth, 'Content-Type': 'application/json; charset=UTF-8',
                    'X-Upload-Content-Type': 'video/mp4', 'X-Upload-Content-Length': str(size)})
        f.seek(0)
        res, _ = call(h['Location'], 'PUT', f.read(), {**auth, 'Content-Type': 'video/mp4'}, timeout=900)
    return res['id']


def save(done, note):
    with open(f'{HERE}/done.json', 'w') as f:
        json.dump(done, f, indent=1, ensure_ascii=False)
        f.write('\n')
    commit('done.json', note)


def commit(name, note):
    if os.environ.get('GITHUB_ACTIONS') != 'true':
        return
    git = lambda *a: subprocess.run(['git', '-C', HERE, *a], check=True)
    git('add', name)
    git('-c', 'user.name=github-actions[bot]', '-c', 'user.email=41898282+github-actions[bot]@users.noreply.github.com',
        'commit', '-qm', note)
    for i in range(4):
        if subprocess.run(['git', '-C', HERE, 'push', '-q']).returncode == 0:
            return
        time.sleep(2 ** i)
        git('pull', '-q', '--rebase')
    raise Stop('Could not save progress, so stopping before the next upload.')


def main():
    if [k for k in KEYS if not os.environ.get(k)]:
        print('::notice::YouTube is not connected yet. Missing secrets: ' + ', '.join(k for k in KEYS if not os.environ.get(k)))
        return 0
    queue = json.load(open(f'{HERE}/queue.json'))
    path = f'{HERE}/done.json'
    done = json.load(open(path)) if os.path.exists(path) else {}
    auth, now, bad = login(), datetime.now(timezone.utc), 0
    ch = channel(auth)
    print('Connected to channel:', ch['snippet']['title'], ch['snippet'].get('customUrl', ''))
    todo = [v for v in queue if v['id'] not in done and not v.get('hold')]
    seen = existing(auth, ch['contentDetails']['relatedPlaylists']['uploads']) if todo else {}
    count = 0
    for v in todo:
        at = datetime.fromisoformat(v['at']) if v.get('at') else None
        if v['title'].strip() in seen:
            done[v['id']] = {'video': seen[v['title'].strip()], 'at': v.get('at'), 'comment': 'skipped'}
            print(v['id'], 'is already on the channel, not uploading again')
            save(done, f'YouTube: {v["id"]} was already uploaded')
            continue
        if at and now - at > LATE:
            print(f'::warning::{v["id"]} missed its time ({v["at"]}); give it a new one')
            continue
        if count == MAX_PER_RUN:
            print('Enough for this run, the rest goes next time')
            break
        try:
            vid = upload(auth, v, at is None or at - now < timedelta(minutes=10))
        except (Stop, OSError) as e:
            if 'uploadLimitExceeded' in str(e) or 'quotaExceeded' in str(e):
                print(f'::warning::Daily YouTube limit reached at {v["id"]}, trying again next hour: {e}')
            else:
                print(f'::error::{v["id"]} failed: {e}')
                bad = 1
                continue  # one broken video must not hold up the others
            break
        count += 1
        done[v['id']] = {'video': vid, 'at': v.get('at') or now.isoformat(timespec='seconds')}
        print(v['id'], '->', f'https://www.youtube.com/shorts/{vid}', v.get('at') or 'public now')
        save(done, f'YouTube: uploaded {v["id"]}')
    for v in queue:
        d = done.get(v['id'])
        if not d or not v.get('at') or d['at'] == v['at']:
            continue
        new = datetime.fromisoformat(v['at'])
        if new - datetime.now(timezone.utc) < timedelta(minutes=10):
            print(f'::warning::{v["id"]} not moved: {v["at"]} is too soon')
            continue
        try:
            info = get(auth, 'videos', part='status', id=d['video']).get('items')
            if not info or info[0]['status']['privacyStatus'] != 'private':
                print(f'::warning::{v["id"]} not moved: it is already public or gone')
                continue
            call(f'{API}/youtube/v3/videos?part=status', 'PUT', json.dumps({'id': d['video'], 'status': {
                'privacyStatus': 'private', 'selfDeclaredMadeForKids': False, 'embeddable': True, 'publicStatsViewable': True,
                'license': 'youtube', 'publishAt': new.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}}).encode(),
                {**auth, 'Content-Type': 'application/json'})
        except Stop as e:
            print(f'::error::{v["id"]} could not be moved: {e}')
            bad = 1
            continue
        print(f'{v["id"]} moved from {d["at"]} to {v["at"]}')
        d['at'] = v['at']
        save(done, f'YouTube: moved {v["id"]}')
    for v in queue:
        d = done.get(v['id'])
        if not d or not v.get('thumb') or d.get('thumb') or d.get('thumb_tries', 0) >= 5:
            continue
        try:
            with urllib.request.urlopen(RAW + urllib.parse.quote(v['thumb']), timeout=60) as r:
                img = r.read()
            call(f'{API}/upload/youtube/v3/thumbnails/set?videoId={d["video"]}&uploadType=media', 'POST', img,
                 {**auth, 'Content-Type': 'image/jpeg'})
            d['thumb'] = v['thumb']
            print(v['id'], 'thumbnail set')
        except (Stop, OSError) as e:
            d['thumb_tries'] = d.get('thumb_tries', 0) + 1
            print(f'::warning::{v["id"]} thumbnail failed: {e}')
        save(done, f'YouTube: thumbnail for {v["id"]}')
    text = {v['id']: v.get('comment') for v in queue}
    for k, d in done.items():
        if 'comment' in d or not text.get(k) or datetime.fromisoformat(d['at']) > datetime.now(timezone.utc) or d.get('tries', 0) >= 3:
            continue
        info = get(auth, 'videos', part='status', id=d['video']).get('items')
        if not info or info[0]['status']['privacyStatus'] != 'public':
            continue
        try:
            d['comment'] = post(auth, 'commentThreads', {'snippet': {'videoId': d['video'], 'topLevelComment': {
                'snippet': {'textOriginal': text[k]}}}}, part='snippet')['id']
            print(k, 'first comment posted')
        except Stop as e:
            d['tries'] = d.get('tries', 0) + 1
            print(f'::warning::{k} comment failed: {e}')
        save(done, f'YouTube: first comment for {k}')
    try:
        stats(auth)
    except Stop as e:
        print(f'::warning::stats failed: {e}')
    return bad


def stats(auth):
    """Print the public numbers of the public videos, so they can be read from the run's notes"""
    ch = get(auth, 'channels', part='statistics,contentDetails', mine='true')['items'][0]
    ids = list(existing(auth, ch['contentDetails']['relatedPlaylists']['uploads']).values())[:50]
    rows, table = [], []
    for i in get(auth, 'videos', part='status', id=','.join(ids)).get('items', []) if ids else []:
        st = i['status']  # an update that leaves these out switches them off, so put them back
        if st.get('embeddable') and st.get('publicStatsViewable'):
            continue
        body = {k: st[k] for k in ('privacyStatus', 'publishAt', 'selfDeclaredMadeForKids') if k in st}
        body.update(embeddable=True, publicStatsViewable=True, license='youtube')
        call(f'{API}/youtube/v3/videos?part=status', 'PUT', json.dumps({'id': i['id'], 'status': body}).encode(),
             {**auth, 'Content-Type': 'application/json'})
        print(f'::notice title=repaired::{i["id"]} embedding and public stats back on, {body["privacyStatus"]} {body.get("publishAt", "")}')
    for i in get(auth, 'videos', part='snippet,statistics,status', id=','.join(ids)).get('items', []) if ids else []:
        if i['status']['privacyStatus'] == 'public':
            n = i['statistics']
            table.append((i['id'], i['snippet']['publishedAt'], n.get('viewCount', 0), n.get('likeCount', 0), n.get('commentCount', 0)))
            rows.append(f"{i['snippet']['publishedAt'][:16]} | {i['snippet']['title']} | {n.get('viewCount', 0)} views, "
                        f"{n.get('likeCount', 0)} likes, {n.get('commentCount', 0)} comments")
    c = ch['statistics']
    now = datetime.now(timezone.utc)
    with open(f'{HERE}/history.csv', 'a') as f:  # time, video, published, views, likes, comments
        for v in table:
            f.write(','.join([now.strftime('%Y-%m-%dT%H:%MZ'), *map(str, v)]) + '\n')
    commit('history.csv', 'YouTube: stats')
    print('::notice title=stats::' + f"{c.get('subscriberCount')} subscribers, {c.get('viewCount')} views in total"
          + ''.join('%0A' + r for r in sorted(rows, reverse=True)))


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Stop as e:
        print(f'::error::{e}')
        sys.exit(1)
