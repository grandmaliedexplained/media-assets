"""Read only: compare the public videos that got no views with the ones that did."""
import json
from upload import channel, existing, get, login
auth = login(); ch = channel(auth)
ids = list(existing(auth, ch['contentDetails']['relatedPlaylists']['uploads']).values())[:50]
for v in get(auth, 'videos', part='snippet,statistics,status,contentDetails,processingDetails,suggestions,fileDetails,topicDetails', id=','.join(ids)).get('items', []):
    if v['status']['privacyStatus'] != 'public' and 'Guru' not in v['snippet']['title']:
        continue
    f = v.get('fileDetails', {}); s = (f.get('videoStreams') or [{}])[0]; c = v['contentDetails']
    print('::notice title=diag::' + json.dumps({'id': v['id'], 't': v['snippet']['title'][:34], 'views': v['statistics'].get('viewCount'), 'pub': v['snippet']['publishedAt'], 'st': {k: x for k, x in v['status'].items() if k not in ('license', 'madeForKids', 'selfDeclaredMadeForKids')},
        'dur': c.get('duration'), 'def': c.get('definition'), 'rating': c.get('contentRating'), 'region': c.get('regionRestriction'), 'licensed': c.get('licensedContent'), 'size': [s.get('widthPixels'), s.get('heightPixels')], 'proc': v.get('processingDetails', {}).get('processingStatus'), 'sugg': v.get('suggestions'), 'at': v['status'].get('publishAt'), 'thumb': c.get('hasCustomThumbnail'), 'topics': [x.split('/')[-1] for x in v.get('topicDetails', {}).get('topicCategories', [])], 'cat': v['snippet'].get('categoryId'), 'lang': v['snippet'].get('defaultAudioLanguage')}, ensure_ascii=True))
