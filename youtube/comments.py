"""List the comments the channel has not answered, and post the replies written in replies.json (comment id -> text).
Only unanswered comments get a reply, so nothing is posted twice. No names, because these notes are public."""
import json, os, sys
from upload import Stop, channel, existing, get, login, post

def main():
    auth = login(); ch = channel(auth); me = ch['id']
    titles = {v: k for k, v in existing(auth, ch['contentDetails']['relatedPlaylists']['uploads']).items()}
    lines, total, page, sent = [], 0, None, 0
    answers = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'replies.json')))
    while True:
        q = {'part': 'snippet,replies', 'allThreadsRelatedToChannelId': me, 'maxResults': 100, 'order': 'time', 'textFormat': 'plainText'}
        if page: q['pageToken'] = page
        res = get(auth, 'commentThreads', **q)
        for t in res.get('items', []):
            s = t['snippet']; top = s['topLevelComment']; c = top['snippet']
            if c.get('authorChannelId', {}).get('value') == me: 
                mine = True
            else:
                mine = False
            replies = t.get('replies', {}).get('comments', [])
            if s['totalReplyCount'] > len(replies):
                replies = get(auth, 'comments', part='snippet', parentId=top['id'], maxResults=100, textFormat='plainText').get('items', [])
            seq = sorted([top] + replies, key=lambda r: r['snippet']['publishedAt'])
            total += sum(r['snippet'].get('authorChannelId', {}).get('value') != me for r in seq)
            last = max([i for i, r in enumerate(seq) if r['snippet'].get('authorChannelId', {}).get('value') == me], default=-1)
            for r in seq[last + 1:]:
                n = r['snippet']
                if r['id'] in answers:
                    post(auth, 'comments', {'snippet': {'parentId': top['id'], 'textOriginal': answers[r['id']]}}, part='snippet')
                    sent += 1
                    continue
                text = ' '.join(n['textDisplay'].split())[:300]
                kind = 'reply' if r is not top else 'comment'
                ctx = f" (answering: {' '.join(c['textDisplay'].split())[:80]})" if r is not top else ''
                lines.append(f"{n['publishedAt'][:16]} | {titles.get(s.get('videoId'), s.get('videoId'))} | {kind} | {n.get('likeCount', 0)} likes | {text}{ctx} | id {r['id']}")
        page = res.get('nextPageToken')
        if not page: break
    esc = lambda x: x.replace('%', '%25')
    print(f'::notice title=comments::{total} comments from viewers, {sent} answered now, {len(lines)} without an answer')
    for i in range(0, len(lines), 12):
        print('::notice title=unanswered::' + '%0A'.join(esc(l) for l in lines[i:i + 12]))

try:
    main()
except Stop as e:
    print(f'::error::{e}'); sys.exit(1)
