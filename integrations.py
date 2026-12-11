"""Lucky AI optional integrations. Credentials must be supplied via private environment variables."""
import os, json, datetime, secrets, sqlite3, subprocess, textwrap
from pathlib import Path
from urllib.parse import urlencode
import httpx
from fastapi import HTTPException

ROOT=Path(__file__).resolve().parent
DB=Path(os.getenv('LUCKYAI_DB_PATH',str(ROOT/'luckyai.db'))).resolve()
TOK=ROOT/'youtube_token.json'
SCOPES=['https://www.googleapis.com/auth/youtube.upload','https://www.googleapis.com/auth/youtube.readonly','https://www.googleapis.com/auth/yt-analytics.readonly']

def init_tables():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB)
    c.execute('CREATE TABLE IF NOT EXISTS schedules(id INTEGER PRIMARY KEY, title TEXT, description TEXT, video_path TEXT, publish_at TEXT, status TEXT DEFAULT "queued", created TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS oauth_state(id INTEGER PRIMARY KEY, state TEXT, created TEXT)')
    c.commit();c.close()

def yt_client():
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
        from googleapiclient.discovery import build
        if not TOK.exists(): return None
        creds=Credentials.from_authorized_user_file(str(TOK),SCOPES)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request());TOK.write_text(creds.to_json(),encoding='utf-8')
        if not creds.valid:return None
        return build('youtube','v3',credentials=creds,cache_discovery=False)
    except Exception:return None

def oauth_url():
    client_id=os.getenv('GOOGLE_CLIENT_ID');secret=os.getenv('GOOGLE_CLIENT_SECRET');redirect=os.getenv('YOUTUBE_REDIRECT_URI')
    if not (client_id and secret and redirect):raise HTTPException(503,'Set GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET and YOUTUBE_REDIRECT_URI in hosting secrets first.')
    state=secrets.token_urlsafe(24);init_tables();c=sqlite3.connect(DB);c.execute('INSERT INTO oauth_state(state,created) VALUES(?,?)',(state,datetime.datetime.now(datetime.timezone.utc).isoformat()));c.commit();c.close()
    return 'https://accounts.google.com/o/oauth2/v2/auth?'+urlencode({'client_id':client_id,'redirect_uri':redirect,'response_type':'code','scope':' '.join(SCOPES),'access_type':'offline','prompt':'consent','state':state})

def oauth_callback(code,state):
    init_tables();c=sqlite3.connect(DB);row=c.execute('SELECT id FROM oauth_state WHERE state=?',(state,)).fetchone();c.execute('DELETE FROM oauth_state WHERE state=?',(state,));c.commit();c.close()
    if not row:raise HTTPException(400,'OAuth state invalid or expired. Please connect again.')
    try:
        from google_auth_oauthlib.flow import Flow
        flow=Flow.from_client_config({'web':{'client_id':os.getenv('GOOGLE_CLIENT_ID'),'client_secret':os.getenv('GOOGLE_CLIENT_SECRET'),'auth_uri':'https://accounts.google.com/o/oauth2/auth','token_uri':'https://oauth2.googleapis.com/token','redirect_uris':[os.getenv('YOUTUBE_REDIRECT_URI')]}},scopes=SCOPES,state=state)
        flow.redirect_uri=os.getenv('YOUTUBE_REDIRECT_URI');flow.fetch_token(code=code);TOK.write_text(flow.credentials.to_json(),encoding='utf-8');return True
    except Exception as e:raise HTTPException(502,'Google OAuth failed: '+str(e)[:200])

def youtube_upload(video_path,title,description,privacy='private',publish_at=None):
    service=yt_client()
    if not service:raise HTTPException(401,'YouTube is not authorized. Connect account in Settings first.')
    p=Path(video_path).resolve()
    if not p.is_file() or ROOT not in p.parents:raise HTTPException(400,'Video must be an existing file inside Lucky AI project media folder.')
    from googleapiclient.http import MediaFileUpload
    body={'snippet':{'title':title[:100],'description':description[:5000],'categoryId':'22'},'status':{'privacyStatus':privacy}}
    if publish_at:
        body['status']={'privacyStatus':'private','publishAt':publish_at,'selfDeclaredMadeForKids':False}
    result=service.videos().insert(part='snippet,status',body=body,media_body=MediaFileUpload(str(p),chunksize=-1,resumable=True)).execute()
    return {'video_id':result.get('id'),'url':'https://youtube.com/watch?v='+result.get('id'),'status':result.get('status',{}).get('uploadStatus')}

def youtube_analytics(days=28):
    service=yt_client()
    if not service:raise HTTPException(401,'YouTube OAuth/Analytics permission not authorized.')
    from googleapiclient.discovery import build
    creds=service._http.credentials
    analytics=build('youtubeAnalytics','v2',credentials=creds,cache_discovery=False)
    end=datetime.date.today();start=end-datetime.timedelta(days=max(1,min(days,365)))
    return analytics.reports().query(ids='channel==MINE',startDate=str(start),endDate=str(end),metrics='views,likes,comments,estimatedMinutesWatched,subscribersGained',dimensions='day',sort='day').execute()

async def trends(query='YouTube',region='US'):
    url='https://trends.google.com/trending/rss?geo='+region.upper()
    try:
        async with httpx.AsyncClient(timeout=20,headers={'User-Agent':'LuckyAI/1.0'}) as client:r=await client.get(url);r.raise_for_status()
        import xml.etree.ElementTree as ET
        root=ET.fromstring(r.text);items=[]
        for item in root.findall('.//item')[:30]:
            title=item.findtext('title','');link=item.findtext('link','');pub=item.findtext('pubDate','')
            if query.lower() in title.lower() or query.lower() in ('','all','youtube'):items.append({'title':title,'link':link,'published':pub})
        return {'source':'Google Trends RSS','region':region,'items':items,'note':'Trend data is external and can change; verify relevance before content creation.'}
    except Exception as e:raise HTTPException(502,'Trends RSS unavailable: '+str(e)[:200])

def create_text_video(title,script,output_name='draft.mp4'):
    """Render a basic narrated-free title/script card video using Pillow + system ffmpeg."""
    import shutil
    ff=shutil.which('ffmpeg')
    if not ff:raise HTTPException(503,'Install FFmpeg on the host to enable MP4 rendering.')
    media=ROOT/'media';media.mkdir(exist_ok=True)
    safe=''.join(ch for ch in output_name if ch.isalnum() or ch in '._-') or 'draft.mp4'
    if not safe.lower().endswith('.mp4'):safe+='.mp4'
    from PIL import Image,ImageDraw,ImageFont
    pages=[title]+[script[i:i+180] for i in range(0,min(len(script),1800),180)]
    frames=media/'frames';frames.mkdir(exist_ok=True)
    for i,txt in enumerate(pages):
        im=Image.new('RGB',(1280,720),(12,18,35));d=ImageDraw.Draw(im)
        try:font=ImageFont.truetype('DejaVuSans.ttf',42);small=ImageFont.truetype('DejaVuSans.ttf',28)
        except:font=small=ImageFont.load_default()
        d.text((80,70),'LUCKY AI • VIDEO DRAFT',font=small,fill=(90,210,220));d.multiline_text((80,170),textwrap.fill(txt,38),font=font,fill='white',spacing=18);d.text((80,650),f'Scene {i+1}/{len(pages)} • Draft—review before publishing',font=small,fill=(160,170,190));im.save(frames/f'{i:04d}.png')
    target=media/safe;pattern=str(frames/'%04d.png')
    run=subprocess.run([ff,'-y','-framerate','1/5','-i',pattern,'-vf','scale=1280:720,format=yuv420p','-r','24',str(target)],capture_output=True,text=True,timeout=180)
    if run.returncode:raise HTTPException(500,'FFmpeg rendering failed: '+run.stderr[-500:])
    return {'file':safe,'path':str(target),'download_url':'/api/media/'+safe,'note':'Text-card video draft only. No generated voice, stock footage, or music.'}
