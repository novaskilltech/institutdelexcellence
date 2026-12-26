#!/usr/bin/env python3
"""Génère le catalogue statique de l'Institut de l'Excellence depuis livres.json.
Usage: python build.py --site-url https://votre-domaine.fr
Dépendances optionnelles : pymupdf + Pillow pour extraire les nouvelles couvertures.
"""
from __future__ import annotations
import argparse, html, json, os, re, textwrap
from pathlib import Path
from urllib.parse import quote, urljoin
ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--site-url',default='',help='URL absolue du site pour les métadonnées sociales (facultatif avant déploiement).')
args=parser.parse_args()
SITE_URL=(args.site_url or os.environ.get('SITE_URL','')).rstrip('/')
APK_DOWNLOAD_URL=os.environ.get('APK_DOWNLOAD_URL','https://github.com/novaskilltech/institutdelexcellence/releases/download/apk-v1/institut-excellence.apk').strip()
APP_VERSION='1.0.0'
books=json.loads((ROOT/'livres.json').read_text(encoding='utf-8'))
videos_path=ROOT/'videos.json'
videos=json.loads(videos_path.read_text(encoding='utf-8')) if videos_path.is_file() else []
books_by_slug={b['slug']:b for b in books}
h=lambda value:html.escape(str(value),quote=True)

def is_arabic_video(v):
    return v is not None and (v.get('langue')=='العربية' or any('\u0600'<=c<='\u06ff' for c in str(v.get('titre',''))))

def extract_yt_info(url):
    u=str(url or '').strip()
    if not u:return '',''
    m=re.search(r'(?:youtube\.com/(?:shorts/|watch\?v=|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})',u)
    yt_id=m.group(1) if m else ''
    is_short='/shorts/' in u.lower()
    return yt_id,('short' if is_short else 'wide')

def safe_video_source(v,prefix=''):
    mp4=str(v.get('video_url') or '').strip()
    if mp4:
        if mp4.startswith('https://'):
            return {'kind':'mp4','src':mp4,'raw_src':mp4,'yt_id':''}
        if re.fullmatch(r'[A-Za-z0-9_./-]+\.(?:mp4|webm|m4v)',mp4) and '..' not in mp4:
            rel=mp4.lstrip('/')
            return {'kind':'mp4','src':prefix+rel,'raw_src':rel,'yt_id':''}
    yt=str(v.get('youtube_url') or v.get('lien_youtube') or '').strip()
    if yt:
        yt_id,_=extract_yt_info(yt)
        if yt_id:
            return {'kind':'youtube','src':f'https://www.youtube-nocookie.com/embed/{yt_id}?autoplay=1&rel=0','raw_src':yt,'yt_id':yt_id}
    return None

def resolve_video_poster(v,prefix=''):
    p=str(v.get('poster') or '').strip()
    if p:
        if p.startswith('https://'):
            return p
        if re.fullmatch(r'[A-Za-z0-9_./-]+\.(?:webp|jpg|jpeg|png)',p) and '..' not in p:
            return prefix+p.lstrip('/')
    lslug=str(v.get('livre_slug') or '').strip()
    if lslug and lslug in books_by_slug:
        return prefix+books_by_slug[lslug]['cover']
    src=safe_video_source(v,prefix)
    if src and src['kind']=='youtube' and src['yt_id']:
        return f"https://i.ytimg.com/vi/{src['yt_id']}/hqdefault.jpg"
    return prefix+'assets/video/poster-9x16.webp'

videos_by_book={}
for _v in videos:
    _ls=str(_v.get('livre_slug') or '').strip()
    if _ls and _ls not in videos_by_book and safe_video_source(_v):
        videos_by_book[_ls]=_v

# Génération des miniatures : première page du véritable PDF, sauf si déjà présente.
for b in books:
    cover=ROOT/'assets/img/couvertures'/f"{b['slug']}.webp"
    b['cover']=f"assets/img/couvertures/{b['slug']}.webp"
    if cover.exists():continue
    pdf=ROOT/b['pdf']
    if not pdf.is_file():raise SystemExit(f"PDF introuvable pour {b['slug']}: {pdf}")
    try:
        import fitz
        from PIL import Image
    except ImportError as e:raise SystemExit('Installer pymupdf et pillow pour générer les couvertures : pip install pymupdf pillow') from e
    with fitz.open(pdf) as doc:
        pix=doc[0].get_pixmap(matrix=fitz.Matrix(1.75,1.75),alpha=False)
    im=Image.frombytes('RGB',(pix.width,pix.height),pix.samples)
    im.save(cover,format='WEBP',quality=88,method=6)

# Métadonnées de partage : chaque livre dispose de sa miniature sociale.
try:
    from PIL import Image,ImageDraw,ImageFont
    SERIF_FONTS=['/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf','C:/Windows/Fonts/georgiab.ttf','C:/Windows/Fonts/georgia.ttf']
    SANS_FONTS=['/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf','C:/Windows/Fonts/arial.ttf','C:/Windows/Fonts/segoeui.ttf']
    ARABIC_BOLD_FONTS=[str(ROOT/'assets/fonts/Amiri-Bold.ttf'),'/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf','C:/Windows/Fonts/tahomabd.ttf','C:/Windows/Fonts/arialbd.ttf','C:/Windows/Fonts/segoeuib.ttf']
    ARABIC_FONTS=[str(ROOT/'assets/fonts/Amiri-Regular.ttf'),'/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf','C:/Windows/Fonts/tahoma.ttf','C:/Windows/Fonts/arial.ttf','C:/Windows/Fonts/segoeui.ttf']
    def is_arabic_book(b):
        return b is not None and (b.get('langue')=='العربية' or any('\u0600'<=c<='\u06ff' for c in str(b.get('titre',''))))
    def F(paths,size):
        for p in paths:
            if Path(p).is_file():
                try:return ImageFont.truetype(p,size)
                except OSError:continue
        return ImageFont.load_default()
    def og_image(book=None,home_lang='fr'):
        W,H=1200,630;im=Image.new('RGB',(W,H),(19,56,47));d=ImageDraw.Draw(im)
        ar=is_arabic_book(book) if book else (home_lang=='ar')
        en=(not book) and (home_lang=='en')
        # Art direction: luminous green circles and small brass ornaments
        d.ellipse((650,-340,1390,390),fill=(25,68,56))
        d.ellipse((790,330,1230,770),outline=(128,115,78),width=2)
        if ar:
            d.line((645,104,760,104),fill=(184,144,83),width=3)
            d.text((760,48),'معهد الإحسان لتعليم القرآن',font=F(ARABIC_BOLD_FONTS,30),fill=(230,209,164),anchor='ra',direction='rtl',language='ar')
        elif en:
            d.line((65,104,180,104),fill=(184,144,83),width=3)
            d.text((65,57),'AL-IHSAN INSTITUTE',font=F(SANS_FONTS,25),fill=(230,209,164))
        else:
            d.line((65,104,180,104),fill=(184,144,83),width=3)
            d.text((65,57),'INSTITUT DE L’EXCELLENCE',font=F(SANS_FONTS,25),fill=(230,209,164))
        if book:
            title=book['titre']
        elif ar:
            title='حياةُ العلمِ في نقله،\nوزكاتُه في نشره.'
        elif en:
            title='Knowledge to transmit.\nBooks to share.'
        else:
            title='Des savoirs à transmettre.\nDes livres à partager.'
        max_chars=28 if ar else (26 if book else 29)
        # Split by character length without cutting words.
        lines=[]
        for segment in title.split('\n'):
            lines+=textwrap.wrap(segment,width=max_chars,break_long_words=False,break_on_hyphens=False)
        top=152 if ar else 161
        for line in lines[:4]:
            if ar:
                d.text((760,top),line,font=F(ARABIC_BOLD_FONTS,54 if book else 62),fill=(249,248,239),anchor='ra',direction='rtl',language='ar')
                top+=96
            else:
                d.text((65,top),line,font=F(SERIF_FONTS,51 if book else 52),fill=(249,248,239))
                top+=80
        if book:
            subtitle=book['accroche']
        elif ar:
            subtitle='دار نشر · علوم القرآن والقراءات والآداب والتزكية'
        elif en:
            subtitle='Publishing House · Spirituality, Quranic sciences, fiqh, history & education'
        else:
            subtitle='Maison d’édition · Spiritualité, Coran, fiqh, histoire & éducation'
        sublines=textwrap.wrap(subtitle,width=52)
        y=max(415 if ar else 420,top+(12 if ar else 8))
        for line in sublines[:2]:
            if ar:
                d.text((760,y),line,font=F(ARABIC_FONTS,26),fill=(205,215,202),anchor='ra',direction='rtl',language='ar')
                y+=40
            else:
                d.text((66,y),line,font=F(SANS_FONTS,21),fill=(205,215,202))
                y+=34
        pill_font=F(ARABIC_BOLD_FONTS if ar else SANS_FONTS,22 if ar else 18)
        if ar:
            if book:
                pill_txt=(book.get('prix') or 'إصدار مدفوع') if (book.get('categorie_id')=='payants' or book.get('payant') or book.get('prix')) else 'مجاني · متاح للجميع'
            else:
                pill_txt='دار نشر · وصول مجاني'
            tb=d.textbbox((0,0),pill_txt,font=pill_font,direction='rtl',language='ar')
            pw=(tb[2]-tb[0])+48
            d.rounded_rectangle((760-pw,544,760,594),radius=20,fill=(239,230,210))
            d.text((736,550),pill_txt,font=pill_font,fill=(23,61,51),anchor='ra',direction='rtl',language='ar')
        else:
            if book:
                pill_txt=(book.get('prix') or 'ÉDITION PAYANTE').upper() if (book.get('categorie_id')=='payants' or book.get('payant') or book.get('prix')) else 'ACCÈS GRATUIT'
            elif en:
                pill_txt='PUBLISHING HOUSE · FREE ACCESS'
            else:
                pill_txt='MAISON D’ÉDITION · ACCÈS LIBRE'
            tb=d.textbbox((0,0),pill_txt,font=pill_font)
            d.rounded_rectangle((65,550,65+(tb[2]-tb[0])+48,591),radius=18,fill=(239,230,210))
            d.text((89,558),pill_txt,font=pill_font,fill=(23,61,51))
        if book:
            cover=Image.open(ROOT/book['cover']).convert('RGB')
            cover.thumbnail((310,515),Image.Resampling.LANCZOS)
            shadow=Image.new('RGBA',(cover.width+20,cover.height+20),(0,0,0,0))
            shadow.paste((0,0,0,35),(8,9,cover.width+17,cover.height+18))
            x=1001-cover.width//2;y=(H-cover.height)//2
            im.paste(shadow,(x-10,y-10),shadow)
            im.paste(cover,(x,y))
        else:
            pool=[b_x for b_x in books if is_arabic_book(b_x)] if ar else books
            if not pool:pool=books
            showcase=[pool[i] for i in (0,len(pool)//2,len(pool)-1) if i<len(pool)]
            positions=[(835,145,210,330),(1015,105,220,350),(925,215,225,360)]
            for b_item,(px,py,mw,mh) in zip(showcase,positions):
                c=Image.open(ROOT/b_item['cover']).convert('RGB')
                c.thumbnail((mw,mh),Image.Resampling.LANCZOS)
                sh=Image.new('RGBA',(c.width+16,c.height+16),(0,0,0,0))
                sh.paste((0,0,0,50),(6,8,c.width+13,c.height+15))
                im.paste(sh,(px-8,py-8),sh)
                im.paste(c,(px,py))
        return im
    for b in books:og_image(b).save(ROOT/'assets/img/partage'/f"{b['slug']}.jpg",quality=88,optimize=True)
    for hl,fname in [('fr','institut-excellence'),('en','institut-excellence-en'),('ar','institut-excellence-ar')]:
        home_og=og_image(None,hl)
        home_og.save(ROOT/'assets/img/partage'/f'{fname}.jpg',quality=89,optimize=True)
        home_og.save(ROOT/'assets/img/partage'/f'{fname}.png',optimize=True)

    def og_video_image(home_lang='fr'):
        W,H=1200,630;im=Image.new('RGB',(W,H),(10,34,28));d=ImageDraw.Draw(im)
        ar=home_lang=='ar'
        en=home_lang=='en'
        d.ellipse((620,-320,1380,430),fill=(18,52,43))
        d.ellipse((770,310,1260,790),outline=(184,144,83),width=2)
        d.ellipse((-180,380,260,820),fill=(15,45,37))
        if ar:
            d.line((645,104,760,104),fill=(212,175,98),width=3)
            d.text((760,48),'معهد الإحسان لتعليم القرآن',font=F(ARABIC_BOLD_FONTS,30),fill=(230,209,164),anchor='ra',direction='rtl',language='ar')
            title='مكتبة الفيديوهات 9/16\nالعلم في مقاطع قصيرة.'
            subtitle='علوم القرآن والقراءات والتزكية والسيرة\nبدون موسيقى · وصول مجاني'
            pill_txt='فيديوهات مجانية · 9/16'
        elif en:
            d.line((65,104,180,104),fill=(212,175,98),width=3)
            d.text((65,57),'AL-IHSAN INSTITUTE',font=F(SANS_FONTS,25),fill=(230,209,164))
            title='9:16 Video Library\nKnowledge in short format.'
            subtitle='Quranic sciences, spirituality, history & education\nFree streaming · No cookies'
            pill_txt='FREE VIDEOS · 9/16'
        else:
            d.line((65,104,180,104),fill=(212,175,98),width=3)
            d.text((65,57),'INSTITUT DE L’EXCELLENCE',font=F(SANS_FONTS,25),fill=(230,209,164))
            title='Vidéothèque 9/16\nSavoirs en format court.'
            subtitle='Coran, spiritualité, histoire, fiqh & éducation\nAccès gratuit · Sans cookie'
            pill_txt='VIDÉOS GRATUITES · 9/16'
        top=152 if ar else 160
        for line in title.split('\n'):
            if ar:
                d.text((760,top),line,font=F(ARABIC_BOLD_FONTS,58),fill=(249,248,239),anchor='ra',direction='rtl',language='ar')
                top+=96
            else:
                d.text((65,top),line,font=F(SERIF_FONTS,50),fill=(249,248,239))
                top+=78
        y=max(415 if ar else 410,top+(14 if ar else 10))
        for line in subtitle.split('\n')[:2]:
            if ar:
                d.text((760,y),line,font=F(ARABIC_FONTS,25),fill=(205,215,202),anchor='ra',direction='rtl',language='ar')
                y+=38
            else:
                d.text((66,y),line,font=F(SANS_FONTS,21),fill=(205,215,202))
                y+=32
        pill_font=F(ARABIC_BOLD_FONTS if ar else SANS_FONTS,22 if ar else 18)
        if ar:
            tb=d.textbbox((0,0),pill_txt,font=pill_font,direction='rtl',language='ar')
            pw=(tb[2]-tb[0])+48
            d.rounded_rectangle((760-pw,538,760,590),radius=22,fill=(212,175,98))
            d.text((736,545),pill_txt,font=pill_font,fill=(10,34,28),anchor='ra',direction='rtl',language='ar')
        else:
            tb=d.textbbox((0,0),pill_txt,font=pill_font)
            d.rounded_rectangle((65,542,65+(tb[2]-tb[0])+48,586),radius=20,fill=(212,175,98))
            d.text((89,552),pill_txt,font=pill_font,fill=(10,34,28))
        # Poster cards in vertical 9/16 ratio
        vpool=[v for v in videos if is_arabic_video(v)] if ar else list(videos)
        posters=[]
        for v in vpool:
            rel=resolve_video_poster(v,'')
            if rel and not rel.startswith('https://') and (ROOT/rel).is_file():
                posters.append(ROOT/rel)
        if len(posters)<3:
            bpool=[b_x for b_x in books if is_arabic_book(b_x)] if ar else books
            for b_x in bpool:
                cp=ROOT/b_x['cover']
                if cp.is_file() and cp not in posters:
                    posters.append(cp)
                if len(posters)>=3:break
        slots=[(812,126,188,334),(994,86,204,362),(898,214,200,356)]
        for p_path,(px,py,tw,th) in zip(posters[:3],slots):
            try:
                c=Image.open(p_path).convert('RGB')
                src_ratio=c.width/max(c.height,1)
                tgt_ratio=tw/th
                if src_ratio>tgt_ratio:
                    nw=int(c.height*tgt_ratio)
                    ox=(c.width-nw)//2
                    c=c.crop((ox,0,ox+nw,c.height))
                else:
                    nh=int(c.width/tgt_ratio)
                    oy=(c.height-nh)//2
                    c=c.crop((0,oy,c.width,oy+nh))
                c=c.resize((tw,th),Image.Resampling.LANCZOS)
                mask=Image.new('L',(tw,th),0)
                ImageDraw.Draw(mask).rounded_rectangle((0,0,tw,th),radius=16,fill=255)
                sh=Image.new('RGBA',(tw+20,th+20),(0,0,0,0))
                ImageDraw.Draw(sh).rounded_rectangle((6,8,tw+14,th+16),radius=18,fill=(0,0,0,85))
                im.paste(sh,(px-8,py-8),sh)
                im.paste(c,(px,py),mask)
                d.rounded_rectangle((px,py,px+tw,py+th),radius=16,outline=(212,175,98),width=2)
            except OSError:
                continue
        # Subtle play emblem on the front poster
        if posters:
            cx,cy=998,392
            d.ellipse((cx-28,cy-28,cx+28,cy+28),fill=(212,175,98),outline=(10,34,28),width=3)
            d.polygon([(cx-8,cy-13),(cx+15,cy),(cx-8,cy+13)],fill=(10,34,28))
        return im

    for hl in ('fr','en','ar'):
        vog=og_video_image(hl)
        vog.save(ROOT/'assets/img/partage'/f'videos-{hl}.jpg',quality=89,optimize=True)
        vog.save(ROOT/'assets/img/partage'/f'videos-{hl}.png',optimize=True)

    # Icônes PWA & Android (192/512 standard, maskable safe-zone, Apple 180, splash 512)
    def generate_pwa_icons():
        icons_dir=ROOT/'assets/img/icons'
        icons_dir.mkdir(parents=True,exist_ok=True)
        favicon_svg=ROOT/'assets/img/favicon.svg'
        targets=['icon-192.png','icon-512.png','icon-maskable-192.png','icon-maskable-512.png','apple-touch-icon.png','splash-512.png']
        if favicon_svg.is_file() and all((icons_dir/name).is_file() for name in targets):
            svg_mtime=favicon_svg.stat().st_mtime
            if all((icons_dir/name).stat().st_mtime>=svg_mtime for name in targets):
                return
        try:
            import fitz
        except ImportError:
            return
        if not favicon_svg.is_file():
            return
        svg_raw=favicon_svg.read_text(encoding='utf-8')
        # Emblème seul sans fond arrondi (pour maskable, Apple et splash screen)
        emblem_svg=re.sub(r'<rect[^>]*/>','',svg_raw)
        def render_svg(svg_text,size):
            with fitz.open(stream=svg_text.encode('utf-8'),filetype='svg') as sdoc:
                page=sdoc[0]
                scale=size/max(page.rect.width,page.rect.height,1)
                pix=page.get_pixmap(matrix=fitz.Matrix(scale,scale),alpha=True)
            return Image.frombytes('RGBA',(pix.width,pix.height),pix.samples).resize((size,size),Image.Resampling.LANCZOS)
        def compose_fullbleed(size,emblem_ratio):
            canvas=Image.new('RGBA',(size,size),(22,59,51,255))
            esize=int(round(size*emblem_ratio))
            emblem=render_svg(emblem_svg,esize)
            off=(size-esize)//2
            canvas.alpha_composite(emblem,(off,off))
            return canvas.convert('RGB')
        render_svg(svg_raw,192).save(icons_dir/'icon-192.png',optimize=True)
        render_svg(svg_raw,512).save(icons_dir/'icon-512.png',optimize=True)
        compose_fullbleed(192,0.72).save(icons_dir/'icon-maskable-192.png',optimize=True)
        compose_fullbleed(512,0.72).save(icons_dir/'icon-maskable-512.png',optimize=True)
        compose_fullbleed(180,0.82).save(icons_dir/'apple-touch-icon.png',optimize=True)
        render_svg(emblem_svg,512).save(icons_dir/'splash-512.png',optimize=True)
    generate_pwa_icons()
except ImportError:
    print('Pillow absent : prévisualisations OpenGraph non régénérées')

ICON='''<svg width="29" height="29" viewBox="0 0 64 64" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="3.7" stroke-linecap="round" stroke-linejoin="round"><path d="M32 18c-7-6-13-7-21-6v33c9-1 15 1 21 6 6-5 12-7 21-6V12c-8-1-14 0-21 6Z"/><path d="M32 18v33M16 22c5 0 8 1 11 4m10 0c3-3 6-4 11-4"/></g></svg>'''

def absolute(path):
    return SITE_URL+'/'+path.lstrip('/') if SITE_URL else path

def meta(title,description,url,og,lang='fr',alternates=None):
    canonical=f'<link rel="canonical" href="{h(absolute(url))}">' if SITE_URL else ''
    ogurl=f'<meta property="og:url" content="{h(absolute(url))}">' if SITE_URL else ''
    alt_tags=''.join(f'<link rel="alternate" hreflang="{h(hl)}" href="{h(absolute(ap))}">' for hl,ap in (alternates or [])) if SITE_URL else ''
    img=absolute(og)
    secure=f'<meta property="og:image:secure_url" content="{h(img)}">' if img.startswith('https://') else ''
    locale='ar_AR' if lang=='ar' else ('en_US' if lang=='en' else 'fr_FR')
    site_name='معهد الإحسان لتعليم القرآن' if lang=='ar' else ('Al-Ihsan Institute' if lang=='en' else 'Institut de l’Excellence')
    is_website=url in ('/','/en/','/ar/','/videos/','/en/videos/','/ar/videos/')
    return f'''<meta name="description" content="{h(description)}">
<meta property="og:type" content="{'website' if is_website else 'book'}">
<meta property="og:locale" content="{locale}">
<meta property="og:site_name" content="{h(site_name)}">
<meta property="og:title" content="{h(title)}">
<meta property="og:description" content="{h(description)}">
<meta property="og:image" content="{h(img)}">
{secure}<meta property="og:image:type" content="image/jpeg"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="{h(title)}">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{h(title)}"><meta name="twitter:description" content="{h(description)}"><meta name="twitter:image" content="{h(img)}"><meta name="twitter:image:alt" content="{h(title)}">
{canonical}{ogurl}{alt_tags}'''

def lang_switcher(prefix,lang='fr',section='home'):
    paths=('videos/index.html','en/videos/index.html','ar/videos/index.html') if section=='videos' else ('index.html','en/index.html','ar/index.html')
    def link(code,label,path):
        cur=' aria-current="page"' if lang==code else ''
        return f'<a href="{prefix}{path}" lang="{code}" hreflang="{code}"{cur}>{label}</a>'
    return f'<div class="lang-switch" role="navigation" aria-label="Language / اللغة">{link("fr","FR",paths[0])}{link("en","EN",paths[1])}{link("ar","العربية",paths[2])}</div>'

def header(prefix,lang='fr',section='home'):
    sw=lang_switcher(prefix,lang,section)
    cur_v=' aria-current="page"' if section=='videos' else ''
    if lang=='ar':
        home=f'{prefix}ar/index.html'
        vids=f'{prefix}ar/videos/index.html'
        return f'''<a class="skip" href="#main">الانتقال إلى المحتوى</a>
<header class="site-header"><div class="container nav"><a class="brand" href="{home}" aria-label="الرئيسية — معهد الإحسان لتعليم القرآن"><span class="brand-mark">{ICON}</span><span><span class="brand-name">معهد الإحسان لتعليم القرآن</span><span class="brand-sub">دار نشر</span></span></a>
<nav class="nav-links" aria-label="التنقل الرئيسي"><a class="nav-video" href="{vids}"{cur_v}>الفيديوهات</a><a href="{home}#catalogue">الإصدارات</a><a class="nav-about" href="{home}#mission">رسالتنا</a><a class="nav-cta" href="{home}#catalogue">اقرأ مجانًا</a></nav>{sw}</div></header>'''
    if lang=='en':
        home=f'{prefix}en/index.html'
        vids=f'{prefix}en/videos/index.html'
        return f'''<a class="skip" href="#main">Skip to content</a>
<header class="site-header"><div class="container nav"><a class="brand" href="{home}" aria-label="Home — Al-Ihsan Institute"><span class="brand-mark">{ICON}</span><span><span class="brand-name">Al-Ihsan Institute</span><span class="brand-sub">Publishing House</span></span></a>
<nav class="nav-links" aria-label="Main navigation"><a class="nav-video" href="{vids}"{cur_v}>Videos</a><a href="{home}#catalogue">Books</a><a class="nav-about" href="{home}#mission">Our mission</a><a class="nav-cta" href="{home}#catalogue">Read for free</a></nav>{sw}</div></header>'''
    home=f'{prefix}index.html'
    vids=f'{prefix}videos/index.html'
    return f'''<a class="skip" href="#main">Aller au contenu</a>
<header class="site-header"><div class="container nav"><a class="brand" href="{home}" aria-label="Accueil — Institut de l’Excellence"><span class="brand-mark">{ICON}</span><span><span class="brand-name">Institut de l’Excellence</span><span class="brand-sub">Maison d’édition</span></span></a>
<nav class="nav-links" aria-label="Navigation principale"><a class="nav-video" href="{vids}"{cur_v}>Vidéos</a><a href="{home}#catalogue">Les ouvrages</a><a class="nav-about" href="{home}#mission">Notre mission</a><a class="nav-cta" href="{home}#catalogue">Lire gratuitement</a></nav>{sw}</div></header>'''

def footer(prefix,lang='fr'):
    if lang=='ar':
        home=f'{prefix}ar/index.html'
        vids=f'{prefix}ar/videos/index.html'
        return f'''<footer class="footer"><div class="container"><div class="footer-top"><div><a class="brand" href="{home}"><span class="brand-mark">{ICON}</span><span><span class="brand-name">معهد الإحسان لتعليم القرآن</span><span class="brand-sub">دار نشر</span></span></a><p class="footer-text">مؤلفات في النقل والتفكر، متاحة للقراءة والتحميل مجانًا.</p></div><nav class="footer-nav" aria-label="روابط التذييل"><a href="{home}#catalogue">الفهرس</a><a href="{vids}">الفيديوهات</a><a href="{home}#application">تطبيق الهاتف</a><a href="{home}#mission">رسالتنا</a><a href="{home}#accueil">الرئيسية</a></nav></div><div class="footer-bottom"><span>© 2026 معهد الإحسان لتعليم القرآن · جميع الحقوق محفوظة على المؤلفات.</span><span class="site-visits" data-visit-counter="institut-excellence-v1" data-visit-key="site-visits">زيارات الموقع : <strong data-visit-count>—</strong></span></div></div></footer><div class="toast" id="toast" role="status" aria-live="polite"></div>'''
    if lang=='en':
        home=f'{prefix}en/index.html'
        vids=f'{prefix}en/videos/index.html'
        return f'''<footer class="footer"><div class="container"><div class="footer-top"><div><a class="brand" href="{home}"><span class="brand-mark">{ICON}</span><span><span class="brand-name">Al-Ihsan Institute</span><span class="brand-sub">Publishing House</span></span></a><p class="footer-text">Works of transmission and reflection, freely available to read and download.</p></div><nav class="footer-nav" aria-label="Footer links"><a href="{home}#catalogue">Catalogue</a><a href="{vids}">Videos</a><a href="{home}#application">Mobile App</a><a href="{home}#mission">Our mission</a><a href="{home}#accueil">Home</a></nav></div><div class="footer-bottom"><span>© 2026 Al-Ihsan Institute · All rights reserved on publications.</span><span class="site-visits" data-visit-counter="institut-excellence-v1" data-visit-key="site-visits">Site visits: <strong data-visit-count>—</strong></span></div></div></footer><div class="toast" id="toast" role="status" aria-live="polite"></div>'''
    home=f'{prefix}index.html'
    vids=f'{prefix}videos/index.html'
    return f'''<footer class="footer"><div class="container"><div class="footer-top"><div><a class="brand" href="{home}"><span class="brand-mark">{ICON}</span><span><span class="brand-name">Institut de l’Excellence</span><span class="brand-sub">Maison d’édition</span></span></a><p class="footer-text">Des ouvrages de transmission et de réflexion, proposés en lecture et en téléchargement gratuits.</p></div><nav class="footer-nav" aria-label="Liens de pied de page"><a href="{home}#catalogue">Catalogue</a><a href="{vids}">Vidéos</a><a href="{home}#application">Application Android</a><a href="{home}#mission">Notre mission</a><a href="{home}#accueil">Accueil</a></nav></div><div class="footer-bottom"><span>© 2026 Institut de l’Excellence · Tous droits réservés sur les ouvrages.</span><span class="site-visits" data-visit-counter="institut-excellence-v1" data-visit-key="site-visits">Visites du site : <strong data-visit-count>—</strong></span></div></div></footer><div class="toast" id="toast" role="status" aria-live="polite"></div>'''

def shell(title,description,url,og,content,prefix='',lang='fr',alternates=None,body_class='',section='home'):
    html_attr='lang="ar" dir="rtl"' if lang=='ar' else f'lang="{lang}"'
    bcls=f' class="{h(body_class)}"' if body_class else ''
    return f'''<!DOCTYPE html><html {html_attr}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#163b33"><meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="default"><meta name="apple-mobile-web-app-title" content="Institut Excellence"><title>{h(title)}</title>
{meta(title,description,url,og,lang,alternates)}
<link rel="icon" href="{prefix}assets/img/favicon.svg" type="image/svg+xml"><link rel="icon" type="image/png" sizes="192x192" href="{prefix}assets/img/icons/icon-192.png"><link rel="apple-touch-icon" sizes="180x180" href="{prefix}assets/img/icons/apple-touch-icon.png"><link rel="manifest" href="{prefix}manifest.webmanifest"><link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link rel="stylesheet" href="{prefix}assets/css/style.css"></head><body{bcls}>{header(prefix,lang,section)}{content}{footer(prefix,lang)}<script defer src="{prefix}assets/js/main.js"></script></body></html>'''

def format_excerpt(text):
    t=str(text).strip()
    return t if t.endswith(('.','!','?','…')) else t+'.'

def is_paid(b):
    return b.get('categorie_id')=='payants' or bool(b.get('payant')) or bool(b.get('prix'))

def safe_audio_meta(b,prefix=''):
    a=b.get('audio')
    if not isinstance(a,dict):return None
    url=str(a.get('url') or '').strip()
    if not url:return None
    if url.startswith('https://'):
        resolved=url
    elif re.fullmatch(r'[A-Za-z0-9_./-]+\.(?:mp3|m4a|ogg|opus|wav)',url) and '..' not in url:
        resolved=prefix+url.lstrip('/')
    else:
        return None
    duree_sec=int(a.get('duree_sec') or 0)
    return {
        'url':resolved,
        'raw_url':url,
        'duree':str(a.get('duree') or '').strip(),
        'duree_sec':duree_sec,
        'langue':str(a.get('langue') or '').strip(),
        'voix':str(a.get('voix') or '').strip(),
        'taille_mo':a.get('taille_mo'),
    }

def iso_duration(seconds):
    s=max(0,int(seconds or 0))
    if not s:return ''
    h_part,rem=divmod(s,3600)
    m_part,s_part=divmod(rem,60)
    out='PT'
    if h_part:out+=f'{h_part}H'
    if m_part:out+=f'{m_part}M'
    if s_part or out=='PT':out+=f'{s_part}S'
    return out

def format_clock(seconds):
    s=max(0,int(seconds or 0))
    if not s:return '00:00'
    h_part,rem=divmod(s,3600)
    m_part,s_part=divmod(rem,60)
    return f'{h_part}:{m_part:02d}:{s_part:02d}' if h_part else f'{m_part:02d}:{s_part:02d}'

def audio_section_html(b,slug,prefix,ar,audio):
    if not audio:return ''
    src=h(audio['url'])
    cover_abs=h(prefix+b['cover'])
    title_h=h(b['titre'])
    author_h=h(b.get('auteur') or ('معهد الإحسان لتعليم القرآن' if ar else 'Institut de l’Excellence'))
    dur_sec=audio['duree_sec']
    dur_clock=format_clock(dur_sec) if dur_sec else '—'
    size_txt=f"{audio['taille_mo']} Mo" if audio.get('taille_mo') else ''
    if ar:
        eyebrow='كتاب صوتي · قراءة باللغة العربية'
        heading=f'استمع إلى « {title_h} »'
        lead='قراءة صوتية كاملة باللغة العربية الفصحى، متاحة مباشرة في المتصفح مع حفظ موضع الاستماع تلقائيًا على جهازك (بدون ملفات تعريف ارتباط).'
        pills=[]
        if audio['duree']:pills.append(f"<span>المدة : <strong>{h(audio['duree'])}</strong></span>")
        if size_txt:pills.append(f"<span>MP3 · {h(size_txt.replace('Mo','م.ب'))}</span>")
        pills.append(f'<span data-audio-counter="{h(slug)}" data-audio-ns="institut-excellence-v1"><strong data-audio-count>—</strong> استماع</span>')
        play_lbl='تشغيل الكتاب الصوتي'
        back_lbl='تراجع 15 ثانية'
        fwd_lbl='تقدم 15 ثانية'
        speed_lbl='سرعة القراءة'
        dl_lbl='↓ تحميل MP3'
        reset_lbl='من البداية'
        status_ready='اضغط للتشغيل — يتم تحميل الصوت عند النقر فقط'
        seek_lbl='شريط التقدم الصوتي'
    else:
        eyebrow='Livre audio · Voix française'
        heading=f'Écouter « {title_h} »'
        lead='Lecture intégrale en français avec voix naturelle. Votre progression est mémorisée automatiquement sur cet appareil (chargement au clic, 0 cookie).'
        pills=[]
        if audio['duree']:pills.append(f"<span>Durée : <strong>{h(audio['duree'])}</strong></span>")
        if size_txt:pills.append(f"<span>MP3 · {h(size_txt)}</span>")
        pills.append(f'<span data-audio-counter="{h(slug)}" data-audio-ns="institut-excellence-v1"><strong data-audio-count>—</strong> écoutes</span>')
        play_lbl='Lancer la lecture audio'
        back_lbl='Reculer de 15 secondes'
        fwd_lbl='Avancer de 15 secondes'
        speed_lbl='Vitesse de lecture'
        dl_lbl='↓ Télécharger le MP3'
        reset_lbl='Recommencer'
        status_ready='Cliquez sur lecture — le fichier audio ne se charge qu’à la demande'
        seek_lbl='Progression de la lecture audio'
    pills_html=''.join(pills)
    play_svg='<svg class="ico-play" width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5.14v13.72a1 1 0 0 0 1.53.85l11.02-6.86a1 1 0 0 0 0-1.7L9.53 4.29A1 1 0 0 0 8 5.14Z"/></svg><svg class="ico-pause" width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" hidden><rect x="6" y="4" width="4.5" height="16" rx="1.5"/><rect x="13.5" y="4" width="4.5" height="16" rx="1.5"/></svg>'
    return f'''<div class="book-audio-box" id="ecouter-livre" data-audio-player data-audio-slug="{h(slug)}" data-audio-src="{src}" data-audio-title="{title_h}" data-audio-author="{author_h}" data-audio-cover="{cover_abs}" data-audio-duration="{dur_sec}" data-audio-lang="{'ar' if ar else 'fr'}"><div class="book-audio-head"><div><span class="eyebrow">{eyebrow}</span><h2 class="serif">{heading}</h2><p class="book-audio-lead">{lead}</p></div><div class="book-audio-pills">{pills_html}</div></div><div class="audio-controls-bar"><div class="audio-primary-btns"><button type="button" class="audio-play-btn" data-audio-toggle aria-label="{h(play_lbl)}" aria-pressed="false">{play_svg}</button><button type="button" class="audio-skip-btn" dir="ltr" data-audio-skip="-15" aria-label="{h(back_lbl)}">−15s</button><button type="button" class="audio-skip-btn" dir="ltr" data-audio-skip="15" aria-label="{h(fwd_lbl)}">+15s</button></div><div class="audio-timeline" dir="ltr"><span class="audio-time" data-audio-current>00:00</span><input type="range" class="audio-seek" data-audio-seek min="0" max="1000" value="0" step="1" aria-label="{h(seek_lbl)}"><span class="audio-time" data-audio-total>{dur_clock}</span></div><div class="audio-extra-btns"><button type="button" class="audio-speed-btn" dir="ltr" data-audio-speed aria-label="{h(speed_lbl)}">1×</button><a class="audio-dl-link" href="{src}" download="{h(slug)}.mp3" rel="noopener">{dl_lbl}</a></div></div><div class="audio-footer-row"><span class="audio-status" data-audio-status role="status" aria-live="polite">{status_ready}</span><span class="audio-resume-pill" data-audio-resume hidden><span data-audio-resume-text></span> <button type="button" class="audio-reset-btn" data-audio-reset>{reset_lbl}</button></span></div><audio preload="none" data-audio-el></audio><noscript><audio controls preload="none" src="{src}" style="width:100%;margin-top:12px"></audio></noscript></div>'''

def card(b,prefix='',ui_lang='fr'):
    ar=is_arabic_book(b)
    has_vid=bool(b.get('lien_youtube') or b.get('video_mp4') or b['slug'] in videos_by_book)
    has_audio=bool(safe_audio_meta(b))
    if ar:
        badge=b.get('prix') or 'مدفوع' if is_paid(b) else 'مجاني'
        dir_attr=' dir="rtl" lang="ar"'
        aria_lbl=f"استعراض {b['titre']}"
        alt_txt=f"غلاف كتاب {b['titre']}"
        pages_txt=f"{b['pages']} صفحة · PDF"+(' · 🎧 صوتي' if has_audio else '')+(' · ▶ فيديو' if has_vid else '')
        more_txt='استعراض <span class="arrow" aria-hidden="true">←</span>'
    elif ui_lang=='en':
        badge=b.get('prix') or 'Paid' if is_paid(b) else 'Free'
        dir_attr=' dir="ltr" lang="fr"'
        aria_lbl=f"Explore {b['titre']}"
        alt_txt=f"Cover of {b['titre']}"
        pages_txt=f"{b['pages']} pages · PDF"+(' · 🎧 Audio' if has_audio else '')+(' · ▶ Video' if has_vid else '')
        more_txt='Explore <span class="arrow" aria-hidden="true">→</span>'
    else:
        badge=b.get('prix') or 'Payant' if is_paid(b) else 'Gratuit'
        dir_attr=''
        aria_lbl=f"Découvrir {b['titre']}"
        alt_txt=f"Couverture du livre {b['titre']}"
        pages_txt=f"{b['pages']} pages · PDF"+(' · 🎧 Audio' if has_audio else '')+(' · ▶ Vidéo' if has_vid else '')
        more_txt='Découvrir <span class="arrow" aria-hidden="true">→</span>'
    audio_kw=' audio livre audio ecoute صوتي استماع' if has_audio else ''
    href=f"{prefix}livres/{h(b['slug'])}/"
    return f'''<article class="book-card" data-book data-category="{h(b['categorie_id'])}" data-search="{h(' '.join([b['titre'],b['accroche'],b['description'],b['collection'],b['categorie'],b.get('auteur','')])+audio_kw)}"><a href="{href}" class="book-media" aria-label="{h(aria_lbl)}"><img class="book-cover" src="{prefix}{h(b['cover'])}" alt="{h(alt_txt)}" loading="lazy"><span class="free-pill">{h(badge)}</span></a><div class="book-body"{dir_attr}><span class="book-collection">{h(b['collection'])}</span><h3 class="book-title"><a href="{href}">{h(b['titre'])}</a></h3><p class="book-excerpt">{h(format_excerpt(b['accroche']))}</p><div class="book-bottom"><span>{pages_txt}</span><a class="link-arrow" href="{href}">{more_txt}</a></div></div></article>'''

CATEGORIES_BY_LANG={
    'fr':[('tout','Tous les livres'),('histoires','Histoire & biographies'),('priere','Prière & spiritualité'),('education','Éducation'),('coran','Sciences du Coran'),('fiqh','Jurisprudence'),('payants','Livres payants')],
    'en':[('tout','All books'),('histoires','History & Biographies'),('priere','Prayer & Spirituality'),('education','Education'),('coran','Quranic Sciences'),('fiqh','Jurisprudence'),('payants','Paid Editions')],
    'ar':[('tout','جميع الكتب'),('histoires','التاريخ والسير'),('priere','العبادة والتزكية'),('education','التربية والتعليم'),('coran','علوم القرآن والقراءات'),('fiqh','الفقه وأصوله'),('payants','إصدارات مدفوعة')],
}
OTHER_CAT_LABEL={'fr':'Autres ouvrages','en':'Other books','ar':'إصدارات أخرى'}
HOME_ALTERNATES=[('fr','/'),('en','/en/'),('ar','/ar/'),('x-default','/')]

def build_home(lang):
    prefix='' if lang=='fr' else '../'
    page_books=[b for b in books if is_arabic_book(b)] if lang=='ar' else books
    n=len(page_books)
    cats=CATEGORIES_BY_LANG[lang]
    seen_cats={k for k,_ in cats[1:]}
    grouped_books=[]
    for key,label in cats[1:]:
        cat_books=[b for b in page_books if b.get('categorie_id')==key]
        if cat_books:
            grouped_books.append((key,label,cat_books))
    other_cat_books=[b for b in page_books if b.get('categorie_id') not in seen_cats]
    if other_cat_books:
        grouped_books.append(('autres',OTHER_CAT_LABEL[lang],other_cat_books))
    active_filter_cats=[cats[0]]+[(k,l) for k,l in cats[1:] if any(g[0]==k for g in grouped_books)]
    filters=''.join(f'<button type="button" class="filter-btn" data-filter="{h(key)}" aria-pressed="{str(i==0).lower()}">{h(label)}</button>' for i,(key,label) in enumerate(active_filter_cats))
    def fmt_cat_count(c):
        if lang=='ar':return f'{c} {"كتب" if c>1 else "كتاب"}'
        if lang=='en':return f'{c} book{"s" if c>1 else ""}'
        return f'{c} ouvrage{"s" if c>1 else ""}'
    books_html=''.join(
        f'<section class="category-group" data-category-group="{h(key)}">'
        f'<div class="category-header"><h3 class="category-title serif">{h(label)}</h3>'
        f'<span class="category-count" data-category-count>{fmt_cat_count(len(cat_books))}</span></div>'
        f'<div class="book-grid">{"".join(card(b,prefix,lang) for b in cat_books)}</div></section>'
        for key,label,cat_books in grouped_books
    )
    if lang=='ar':
        hero_books=list(reversed(page_books[-3:])) if len(page_books)>=3 else page_books[:3]
    else:
        hero_books=[page_books[i] for i in (2,1,3) if i<len(page_books)] or page_books[:3]
    hero_imgs=''.join(f'<img class="hero-book {cls}" src="{prefix}{h(b["cover"])}" alt="" aria-hidden="true" loading="eager">' for cls,b in zip(['one','two','three'],hero_books))
    latest_books=list(reversed(page_books[-7:])) if page_books else []
    new_badge='جديد' if lang=='ar' else ('New' if lang=='en' else 'Nouveau')
    def release_card(b,hidden=False):
        is_ar_t=any('\u0600'<=c<='\u06ff' for c in b['titre'])
        dir_attr=' dir="rtl"' if is_ar_t else ' dir="ltr"'
        tab_attr=' tabindex="-1"' if hidden else ''
        if hidden:
            alt_text=' alt=""'
        elif lang=='ar':
            alt_text=f' alt="غلاف كتاب {h(b["titre"])}"'
        elif lang=='en':
            alt_text=f' alt="Cover of {h(b["titre"])}"'
        else:
            alt_text=f' alt="Couverture de {h(b["titre"])}"'
        return (
            f'<a class="release-3d-card" href="{prefix}livres/{h(b["slug"])}/"{tab_attr}>'
            f'<span class="release-3d-cover-wrap">'
            f'<img class="release-3d-cover" src="{prefix}{h(b["cover"])}"{alt_text} loading="lazy">'
            f'<span class="release-3d-badge">{new_badge}</span>'
            f'</span>'
            f'<span class="release-3d-title"{dir_attr}>{h(b["titre"])}</span>'
            f'</a>'
        )
    releases_primary=''.join(release_card(b,False) for b in latest_books)
    releases_clone=''.join(release_card(b,True) for b in latest_books)
    if lang=='ar':
        t={
            'url':'/ar/','og':'assets/img/partage/institut-excellence-ar.jpg','out':ROOT/'ar'/'index.html',
            'page_title':'معهد الإحسان لتعليم القرآن — دار نشر | علوم القرآن والقراءات والتزكية',
            'page_desc':'دار نشر معهد الإحسان لتعليم القرآن: كتب في علوم القرآن والقراءات والآداب والتزكية متاحة للقراءة والتحميل مجانًا بصيغة PDF.',
            'hero_eyebrow':'دار نشر · وصول مجاني',
            'hero_h1':'حياةُ العلمِ في <em>نقله،</em><br>وزكاتُه في نشره.',
            'hero_copy':'دار نشر معهد الإحسان لتعليم القرآن: إصدارات في علوم القرآن والقراءات والآداب والتزكية صيغت بعناية للفهم والتعلم والارتقاء.',
            'hero_cta1':'تصفّح الإصدارات','hero_arrow':'↙','hero_cta2':'شاهد الفيديو (3 دقائق)','hero_cta3':'رسالة المعهد',
            'note1':'قراءة حرة','note2':'ملفات PDF مجانية','note3':'بدون تسجيل',
            'hero_art_lbl':'مختارات من أغلفة إصداراتنا',
            'hero_seal':f'{n} {"كتب متاحة" if n>1 else "كتاب متاح"}',
            'rel_aria':'أحدث إصدارات المعهد','rel_eyebrow':f'✦ أحدث الإصدارات · آخر {len(latest_books)} كتب','rel_sub':'مرّر المؤشر للإيقاف المؤقت · انقر لاستعراض الكتاب',
            'vid_eyebrow':'فيديو تعريفي · 3 دقائق','vid_h2':'لماذا نعود إلى <em>القراءة</em> اليوم؟',
            'vid_lead':f'كانت أول كلمة نزلت «اقرأ!». أمام ضجيج الشاشات وهجر الكتاب، تعرّف في ثلاث دقائق على روح دار النشر لدينا ومحاورنا الستة عبر {len(books)} إصدارًا.',
            'vid_p1':'تعليق صوتي باللغة الفرنسية مع ترجمة مدمجة (بدون موسيقى)','vid_p2':'عرض مرئي للمجموعات الست في الفهرس','vid_p3':'تنسيق تلقائي مناسب (16:9 للحاسوب · 9:16 للهاتف)',
            'vid_btn':'تشغيل الفيديو (03:00)','vid_wa':'مشاركة عبر واتساب','vid_stats':'تمت مشاهدته','vid_stats_end':'مرة · تحميل عند الطلب (بدون ملفات تعريف ارتباط)',
            'vid_facade_lbl':'تشغيل الفيديو التعريفي: لماذا نعود إلى القراءة (3 دقائق)','vid_alt':'معاينة الفيديو: اقرأ باسم ربك — عرض إصدارات المعهد',
            'vid_ov_title':'استمع إلى نداء القراءة','vid_ov_sub':'03:00 · تعليق صوتي فرنسي مع ترجمة · بدون موسيقى','vid_noscript':'تشغيل الفيديو التعريفي (MP4، 3 دقائق)',
            'cat_eyebrow':'مكتبتنا العربية','cat_h2':'إصدارات المعهد باللغة العربية','cat_intro':'مؤلفات عربية في علوم القرآن والقراءات والتزكية والأخلاق، متاحة للقراءة والتحميل مجانًا.',
            'filter_aria':'تصفية الكتب حسب التصنيف','search_sr':'ابحث عن كتاب','search_ph':'ابحث عن كتاب…',
            'results_init':f'{n} {"كتب معروضة" if n>1 else "كتاب معروض"}',
            'empty1':'لا يوجد كتاب يطابق هذا البحث.','empty2':'جرّب كلمة أخرى أو اختر «جميع الكتب».',
            'mis_eyebrow':'رسالة المعهد','mis_quote':'نشر كتب تجعل العلم <em>أوضح، وأقرب، وأنفع.</em>',
            'mis_p1':'<strong>منهجنا التحريري:</strong> قراءة ميسّرة دون تفريط في الدقة العلمية، وإخراج متقن، ومراجع تعين على التعمّق.','mis_p2':'تُقدّم الإصدارات للقراءة والتحميل مجانًا، مع حفظ حقوق النشر والملكية لكل مؤلّف.',
            'step1':'تعليم ميسّر','step2':'مصادر ومراجع موثّقة','step3':'نشر حر ومجاني',
            'pro_eyebrow':'مكتبة مفتوحة للجميع','pro_h2':'كتاب واحد قد يصنع الفارق.','pro_p':'اختر عنوانًا، واقرأه مباشرة، أو حمّل نسخة PDF، أو شارك المعهد مع غيرك.',
            'pro_cta':'تصفّح الفهرس',
            'app_eyebrow':'تطبيق الهاتف · أندرويد & PWA','app_h2':'تصفّح المكتبة من <em>تطبيق الهاتف</em>.',
            'app_lead':'ثبّت تطبيق المعهد مجانًا على هاتفك (أندرويد أو آيفون) للوصول السريع بملء الشاشة، مع تحديث تلقائي لجميع الإصدارات الجديدة والكتب الصوتية.',
            'app_p1':'ملف APK خفيف جدًا (< 1 م.ب) · بدون إعلانات وبدون حساب','app_p2':'تحديث تلقائي للكتب الجديدة دون إعادة التثبيت','app_p3':'استماع صوتي في الخلفية وتصفح سريع للهاتف',
            'app_pwa_btn':'تثبيت تطبيق الويب (PWA)','app_apk_btn':f'تحميل ملف APK لأندرويد (v{APP_VERSION})',
            'app_dl_lbl':'تحميل للتطبيق','app_guide_sum':'كيف أثبّت ملف APK على أندرويد؟ (3 خطوات)',
            'app_s1':'اضغط على «تحميل ملف APK لأندرويد» وانتظر اكتمال التنزيل.','app_s2':'افتح الملف المُنزّل <code>institut-excellence.apk</code> واسمح بالتثبيت من متصفحك عند الطلب.','app_s3':'افتح «Institut Excellence» من الشاشة الرئيسية واستمتع بالمكتبة بملء الشاشة.',
            'app_badge':'v'+APP_VERSION+' · APK أندرويد & PWA',
            'wa_home':quote(f"معهد الإحسان لتعليم القرآن — دار نشر: كتب في علوم القرآن والقراءات والتزكية مجانًا {absolute('/ar/')}" if SITE_URL else "معهد الإحسان لتعليم القرآن — دار نشر"),
            'wa_vid':quote(f"«اقرأ!» تعرّف في 3 دقائق على إصدارات المعهد ({len(books)} كتابًا مجانًا بصيغة PDF): {absolute('/ar/#presentation')}" if SITE_URL else "فيديو تعريفي — معهد الإحسان لتعليم القرآن"),
        }
    elif lang=='en':
        t={
            'url':'/en/','og':'assets/img/partage/institut-excellence-en.jpg','out':ROOT/'en'/'index.html',
            'page_title':'Al-Ihsan Institute — Publishing House | Quranic Sciences, Spirituality & History',
            'page_desc':'Al-Ihsan Institute Publishing House: books on spirituality, Quranic sciences, fiqh, history, biographies, education and calligraphy, free to read and download as PDF.',
            'hero_eyebrow':'Publishing House · Free Access',
            'hero_h1':'Knowledge to <em>transmit.</em><br>Books to share.',
            'hero_copy':'Al-Ihsan Institute Publishing House: books on spirituality, Quranic sciences, fiqh, history and education crafted to help you understand, learn and grow.',
            'hero_cta1':'Explore the books','hero_arrow':'↗','hero_cta2':'Watch video (3 min)','hero_cta3':'Our mission',
            'note1':'Free reading','note2':'Free PDFs','note3':'No sign-up',
            'hero_art_lbl':'Selected covers from our catalogue',
            'hero_seal':f'{n} book{"s" if n>1 else ""} to discover',
            'rel_aria':'New releases from the Institute','rel_eyebrow':f'✦ New releases · Latest {len(latest_books)} books','rel_sub':'Hover to pause · Click to explore',
            'vid_eyebrow':'Video manifesto · 3 minutes','vid_h2':'Why reconnect with <em>reading</em> today?',
            'vid_lead':f'The very first revealed word was “Iqra’ — Read!”. Amid the noise of screens, discover in three minutes the spirit of our publishing house and the 6 main themes across our {n} books.',
            'vid_p1':'French voice-over &amp; embedded subtitles (no music)','vid_p2':'Animated presentation of the 6 catalogue collections','vid_p3':'Auto-adapted format (16:9 desktop · 9:16 mobile)',
            'vid_btn':'Play video (03:00)','vid_wa':'Share on WhatsApp','vid_stats':'Already','vid_stats_end':'views · Load on demand (0 cookies)',
            'vid_facade_lbl':'Play presentation video: Why reconnect with reading (3 minutes)','vid_alt':'Video preview: Read in the name of your Lord — Al-Ihsan Institute books',
            'vid_ov_title':'Watch the call to reading','vid_ov_sub':'03:00 · French voice-over &amp; subtitles · No music','vid_noscript':'Play presentation video (MP4, 3 min)',
            'cat_eyebrow':'Our library','cat_h2':'Books of Al-Ihsan Institute','cat_intro':'Works of transmission, pedagogy and reflection, free to read online or download as PDF (in their original French or Arabic edition).',
            'filter_aria':'Filter books by category','search_sr':'Search for a book','search_ph':'Search a book…',
            'results_init':f'{n} book{"s" if n>1 else ""} shown',
            'empty1':'No books match this search.','empty2':'Try another keyword or select “All books”.',
            'mis_eyebrow':'Our vocation','mis_quote':'Publishing books that make knowledge <em>clearer, closer and more useful.</em>',
            'mis_p1':'<strong>Our editorial line:</strong> accessible reading without compromising rigor, careful design, and references to go further.','mis_p2':'Publications are offered free to read and download. Free access does not waive copyright: each work retains its terms and attributions.',
            'step1':'Accessible pedagogy','step2':'Reliable sources & references','step3':'Free transmission',
            'pro_eyebrow':'An open library','pro_h2':'One book can make the difference.','pro_p':'Pick a title, read it online, download its PDF, or share Al-Ihsan Institute with others.',
            'pro_cta':'Browse catalogue',
            'app_eyebrow':'Mobile App · Android APK & PWA','app_h2':'Carry the library in our <em>mobile app</em>.',
            'app_lead':'Install Al-Ihsan Institute for free on Android or iPhone for full-screen reading, background audiobooks, and automatic updates whenever new titles are released.',
            'app_p1':'Ultra-light APK (< 1 MB) · No ads, no account required','app_p2':'Catalogue updates automatically with no re-install','app_p3':'Full-screen mode, background audio & fast mobile access',
            'app_pwa_btn':'Install Web App (PWA)','app_apk_btn':f'Download Android APK (v{APP_VERSION})',
            'app_dl_lbl':'APK downloads','app_guide_sum':'How to install the Android APK? (3 quick steps)',
            'app_s1':'Tap “Download Android APK” and wait for the file to download.','app_s2':'Open <code>institut-excellence.apk</code> and allow installation from your browser if prompted.','app_s3':'Launch “Institut Excellence” from your home screen in full-screen mode.',
            'app_badge':'v'+APP_VERSION+' · Android APK & PWA',
            'wa_home':quote(f"Al-Ihsan Institute — Publishing House: free books on spirituality, Quranic sciences, fiqh, history and education {absolute('/en/')}" if SITE_URL else "Al-Ihsan Institute — Publishing House"),
            'wa_vid':quote(f"“Iqra’ — Read!” Discover in 3 minutes the {n} books of Al-Ihsan Institute (free PDFs): {absolute('/en/#presentation')}" if SITE_URL else "“Iqra’ — Read!” Video presentation — Al-Ihsan Institute"),
        }
    else:
        t={
            'url':'/','og':'assets/img/partage/institut-excellence.jpg','out':ROOT/'index.html',
            'page_title':'Institut de l’Excellence — Maison d’édition | Savoirs, spiritualité & histoire',
            'page_desc':'Maison d’édition de l’Institut de l’Excellence : ouvrages de spiritualité, sciences du Coran, fiqh, histoire, biographies, éducation et calligraphie en lecture libre et éditions PDF.',
            'hero_eyebrow':'Maison d’édition · Accès libre',
            'hero_h1':'Le savoir se <em>transmet.</em><br>Il se partage.',
            'hero_copy':'Maison d’édition de l’Institut de l’Excellence : des livres de spiritualité, sciences du Coran, fiqh, histoire et éducation conçus pour comprendre, apprendre et progresser.',
            'hero_cta1':'Explorer les ouvrages','hero_arrow':'↗','hero_cta2':'Voir la vidéo (3 min)','hero_cta3':'Découvrir l’Institut',
            'note1':'Lecture libre','note2':'PDF gratuits','note3':'Sans inscription',
            'hero_art_lbl':'Sélection de couvertures de nos livres',
            'hero_seal':f'{n} ouvrages à découvrir',
            'rel_aria':'Nouveautés de l’Institut','rel_eyebrow':f'✦ Nouveautés · {len(latest_books)} dernières parutions','rel_sub':'Survolez pour mettre en pause · Cliquez pour découvrir',
            'vid_eyebrow':'Manifeste vidéo · 3 minutes','vid_h2':'Pourquoi renouer avec <em>la lecture</em> aujourd’hui ?',
            'vid_lead':f'Le tout premier mot révélé fut « Iqra’ — Lis ! ». Face au tumulte des écrans et au délaissement du livre, découvrez en trois minutes l’esprit de notre maison d’édition et les 6 grandes thématiques de nos {n} ouvrages.',
            'vid_p1':'Voix off française &amp; sous-titres intégrés (sans musique)','vid_p2':'Présentation animée des 6 collections du catalogue','vid_p3':'Format adapté automatiquement (16:9 PC · 9:16 mobile)',
            'vid_btn':'Lancer la vidéo (03:00)','vid_wa':'Partager sur WhatsApp','vid_stats':'Déjà','vid_stats_end':'visionnages · Chargement à la demande (0 cookie)',
            'vid_facade_lbl':'Lancer la vidéo de présentation : Pourquoi renouer avec la lecture (3 minutes)','vid_alt':'Aperçu de la vidéo : Lis, au nom de ton Seigneur — Présentation des ouvrages de l’Institut de l’Excellence',
            'vid_ov_title':'Écouter l’appel à la lecture','vid_ov_sub':'03:00 · Voix off &amp; sous-titres · Sans musique','vid_noscript':'Lire la vidéo de présentation (MP4, 3 min)',
            'cat_eyebrow':'Notre bibliothèque','cat_h2':'Les ouvrages de l’Institut','cat_intro':'Des textes de transmission, de pédagogie et de réflexion, à consulter ou à conserver gratuitement.',
            'filter_aria':'Filtrer les livres par catégorie','search_sr':'Rechercher un ouvrage','search_ph':'Rechercher un livre…',
            'results_init':f'{n} ouvrages affichés',
            'empty1':'Aucun livre ne correspond à cette recherche.','empty2':'Essayez un autre mot ou sélectionnez « Tous les livres ».',
            'mis_eyebrow':'La vocation de l’Institut','mis_quote':'Éditer des livres qui rendent les savoirs <em>plus clairs, plus proches et plus utiles.</em>',
            'mis_p1':'<strong>Notre ligne éditoriale :</strong> une lecture accessible sans renoncer à la rigueur, une présentation soignée et des références permettant d’aller plus loin.','mis_p2':'Les publications sont offertes en lecture et au téléchargement. La gratuité ne supprime pas les droits d’auteur : chaque ouvrage conserve ses mentions et ses conditions d’utilisation.',
            'step1':'Pédagogie accessible','step2':'Sources & références','step3':'Transmission libre',
            'pro_eyebrow':'Une bibliothèque ouverte','pro_h2':'Un livre peut faire la différence.','pro_p':'Choisissez un titre, lisez-le en ligne, téléchargez son PDF ou partagez l’Institut.',
            'pro_cta':'Consulter le catalogue',
            'app_eyebrow':'Application mobile · Android APK & PWA','app_h2':'Emportez toute la bibliothèque en <em>application</em>.',
            'app_lead':'Installez gratuitement Institut de l’Excellence sur votre téléphone (Android ou iPhone) : affichage plein écran, livres audio en arrière-plan et catalogue toujours à jour automatiquement.',
            'app_p1':'APK Android ultra-léger (< 1 Mo) · 0 pub, 0 inscription','app_p2':'Nouveaux livres et audios visibles instantanément sans mise à jour','app_p3':'Plein écran natif, lecture audio écran verrouillé et accès rapide',
            'app_pwa_btn':'Installer l’application (PWA)','app_apk_btn':f'Télécharger l’APK Android (v{APP_VERSION})',
            'app_dl_lbl':'téléchargements APK','app_guide_sum':'Comment installer l’APK sur Android ? (3 étapes)',
            'app_s1':'Appuyez sur « Télécharger l’APK Android » et attendez la fin du téléchargement (< 1 Mo).','app_s2':'Ouvrez le fichier <code>institut-excellence.apk</code> puis autorisez l’installation depuis votre navigateur si Android le demande.','app_s3':'Lancez « Institut Excellence » depuis votre écran d’accueil en mode plein écran.',
            'app_badge':'v'+APP_VERSION+' · APK Android & PWA',
            'wa_home':quote(f"Institut de l’Excellence — Maison d’édition : ouvrages de spiritualité, sciences du Coran, fiqh, histoire et éducation en accès libre {absolute('/')}" if SITE_URL else "Institut de l’Excellence — Maison d’édition"),
            'wa_vid':quote(f"« Iqra’ — Lis ! » Découvrez en 3 minutes les {n} ouvrages de l’Institut de l’Excellence (accès gratuit en PDF & éditions papier) : {absolute('/#presentation')}" if SITE_URL else "« Iqra’ — Lis ! » Présentation vidéo — Institut de l’Excellence"),
        }
    releases_section=(
        f'<section class="new-releases" aria-label="{h(t["rel_aria"])}">'
        f'<div class="container new-releases-head">'
        f'<span class="eyebrow">{t["rel_eyebrow"]}</span>'
        f'<span class="new-releases-sub">{t["rel_sub"]}</span>'
        f'</div>'
        f'<div class="marquee-3d"><div class="marquee-track">'
        f'<div class="marquee-group">{releases_primary}</div>'
        f'<div class="marquee-group" aria-hidden="true">{releases_clone}</div>'
        f'</div></div></section>'
    ) if latest_books else ''
    home_videos=[v for v in videos if safe_video_source(v) and (is_arabic_video(v) if lang=='ar' else True)]
    if lang=='ar':
        vid_lib_cta=f'<a class="btn btn-ghost-light" href="{prefix}ar/videos/index.html">مكتبة الفيديوهات 9/16 ({len(home_videos)}) ←</a>'
    elif lang=='en':
        vid_lib_cta=f'<a class="btn btn-ghost-light" href="{prefix}en/videos/index.html">9:16 Video Library ({len(home_videos)}) →</a>'
    else:
        vid_lib_cta=f'<a class="btn btn-ghost-light" href="{prefix}videos/index.html">Vidéothèque 9/16 ({len(home_videos)}) →</a>'
    content=f'''<main id="main"><section class="hero" id="accueil"><div class="container hero-grid"><div><span class="eyebrow">{t['hero_eyebrow']}</span><h1 class="serif">{t['hero_h1']}</h1><p class="hero-copy">{t['hero_copy']}</p><div class="hero-actions"><a class="btn btn-primary" href="#catalogue">{t['hero_cta1']} <span aria-hidden="true">{t['hero_arrow']}</span></a><a class="btn btn-video-hero" href="#presentation" data-play-promo><span class="play-dot" aria-hidden="true">▶</span> {t['hero_cta2']}</a><a class="btn btn-outline" href="#mission">{t['hero_cta3']}</a></div><div class="hero-notes"><span><span class="mini-check" aria-hidden="true">✦</span> {t['note1']}</span><span><span class="mini-check" aria-hidden="true">✦</span> {t['note2']}</span><span><span class="mini-check" aria-hidden="true">✦</span> {t['note3']}</span></div></div><div class="hero-art" aria-label="{h(t['hero_art_lbl'])}">{hero_imgs}<div class="hero-seal"><span aria-hidden="true">✦</span> {t['hero_seal']}</div></div></div></section>
{releases_section}
<section class="section video-showcase" id="presentation"><div class="container video-grid"><div class="video-copy"><span class="eyebrow">{t['vid_eyebrow']}</span><h2 class="serif">{t['vid_h2']}</h2><p class="video-lead">{t['vid_lead']}</p><ul class="video-points"><li><span aria-hidden="true">✦</span> {t['vid_p1']}</li><li><span aria-hidden="true">✦</span> {t['vid_p2']}</li><li><span aria-hidden="true">✦</span> {t['vid_p3']}</li></ul><div class="video-actions"><button type="button" class="btn btn-gold" data-play-promo><span aria-hidden="true">▶</span> {t['vid_btn']}</button>{vid_lib_cta}<a class="btn btn-ghost-light" href="https://wa.me/?text={t['wa_vid']}" target="_blank" rel="noopener">{t['vid_wa']}</a></div><p class="video-stats" data-video-counter="promo-appel-lecture" data-video-ns="institut-excellence-v1"><span aria-hidden="true">◈</span> {t['vid_stats']} <strong data-video-count>—</strong> {t['vid_stats_end']}</p></div><div class="video-stage" data-promo-stage data-src-desktop="{prefix}assets/video/appel-lecture-16x9.mp4" data-src-mobile="{prefix}assets/video/appel-lecture-9x16.mp4" data-poster-desktop="{prefix}assets/video/poster-16x9.webp" data-poster-mobile="{prefix}assets/video/poster-9x16.webp"><button type="button" class="video-facade" data-promo-trigger aria-label="{h(t['vid_facade_lbl'])}"><picture><source media="(max-width: 680px)" srcset="{prefix}assets/video/poster-9x16.webp"><img src="{prefix}assets/video/poster-16x9.webp" alt="{h(t['vid_alt'])}" loading="lazy"></picture><span class="video-play-overlay"><span class="video-play-circle" aria-hidden="true">▶</span><span class="video-play-text"><strong>{t['vid_ov_title']}</strong><span>{t['vid_ov_sub']}</span></span></span></button><video class="video-player" data-promo-video controls playsinline preload="none" hidden></video><noscript><p class="video-noscript"><a href="{prefix}assets/video/appel-lecture-16x9.mp4">{t['vid_noscript']}</a></p></noscript></div></div></section>
<section class="section catalogue" id="catalogue"><div class="container"><div class="section-header"><div><span class="eyebrow">{t['cat_eyebrow']}</span><h2 class="serif">{t['cat_h2']}</h2></div><p class="section-intro">{t['cat_intro']}</p></div><div class="toolbar"><div class="filters" role="group" aria-label="{h(t['filter_aria'])}">{filters}</div><label class="search" for="book-search"><span aria-hidden="true">⌕</span><span class="sr-only">{t['search_sr']}</span><input id="book-search" type="search" placeholder="{h(t['search_ph'])}" autocomplete="off"></label></div><p class="results-count" id="results-count" role="status" aria-live="polite">{t['results_init']}</p><div class="category-groups" id="books">{books_html}</div><div class="empty-state" id="empty-results"><p>{t['empty1']}</p><p>{t['empty2']}</p></div></div></section>
<section class="section mission" id="mission"><div class="container"><div class="mission-grid"><div><span class="eyebrow">{t['mis_eyebrow']}</span><blockquote>{t['mis_quote']}</blockquote></div><div class="mission-copy"><p>{t['mis_p1']}</p><p>{t['mis_p2']}</p></div></div><div class="steps"><div class="step"><span class="step-symbol" aria-hidden="true">✧</span> {t['step1']}</div><div class="step"><span class="step-symbol" aria-hidden="true">◈</span> {t['step2']}</div><div class="step"><span class="step-symbol" aria-hidden="true">⌁</span> {t['step3']}</div></div></div></section>
<section class="section app-showcase" id="application" data-app-promo><div class="container app-grid"><div class="app-copy"><span class="eyebrow">{t['app_eyebrow']}</span><h2 class="serif">{t['app_h2']}</h2><p class="app-lead">{t['app_lead']}</p><ul class="app-points"><li><span aria-hidden="true">✦</span> {t['app_p1']}</li><li><span aria-hidden="true">✦</span> {t['app_p2']}</li><li><span aria-hidden="true">✦</span> {t['app_p3']}</li></ul><div class="app-actions"><a class="btn btn-gold" href="{h(APK_DOWNLOAD_URL)}" download="institut-excellence.apk" rel="noopener" data-apk-download data-dl-trigger="app-android-apk"><span aria-hidden="true">↓</span> {t['app_apk_btn']}</a><button type="button" class="btn btn-ghost-light" data-pwa-install><span aria-hidden="true">＋</span> {t['app_pwa_btn']}</button></div><p class="app-pwa-hint" data-pwa-hint role="status" aria-live="polite" hidden></p><p class="app-stats" data-dl-counter="app-android-apk" data-dl-ns="institut-excellence-v1"><span aria-hidden="true">◈</span> <strong data-dl-count>—</strong> {t['app_dl_lbl']} · <span>{h(t['app_badge'])}</span></p><details class="app-guide"><summary>{t['app_guide_sum']}</summary><ol><li>{t['app_s1']}</li><li>{t['app_s2']}</li><li>{t['app_s3']}</li></ol></details></div><div class="app-device" aria-hidden="true"><div class="app-phone"><div class="app-phone-notch"></div><img class="app-phone-icon" src="{prefix}assets/img/icons/icon-192.png" alt="" width="84" height="84" loading="lazy"><strong class="app-phone-name">Institut Excellence</strong><span class="app-phone-sub">{len(books)} PDF · {sum(1 for x in books if safe_audio_meta(x))} Audio · FR / EN / العربية</span><div class="app-phone-pills"><span>PWA</span><span>Android APK</span><span>0 Pub</span></div></div></div></div></section>
<section class="promise"><div class="container promise-grid"><div><span class="eyebrow">{t['pro_eyebrow']}</span><h2>{t['pro_h2']}</h2><p>{t['pro_p']}</p></div><div class="hero-actions"><a class="btn" href="#catalogue">{t['pro_cta']} <span aria-hidden="true">{t['hero_arrow']}</span></a><a class="btn btn-outline" href="https://wa.me/?text={t['wa_home']}" target="_blank" rel="noopener">{t['vid_wa']}</a></div></div></section></main>'''
    t['out'].parent.mkdir(parents=True,exist_ok=True)
    t['out'].write_text(shell(t['page_title'],t['page_desc'],t['url'],t['og'],content,prefix,lang,HOME_ALTERNATES),encoding='utf-8')

for hl in ('fr','en','ar'):
    build_home(hl)

VIDEOS_ALTERNATES=[('fr','/videos/'),('en','/en/videos/'),('ar','/ar/videos/'),('x-default','/videos/')]
BOOK_VIDEO_ROW_LABEL={'fr':'Livres en vidéo','en':'Books in Video','ar':'كتب بالفيديو'}

def build_videos_page(lang):
    prefix='../' if lang=='fr' else '../../'
    url='/videos/' if lang=='fr' else f'/{lang}/videos/'
    out=(ROOT/'videos'/'index.html') if lang=='fr' else (ROOT/lang/'videos'/'index.html')
    cats=CATEGORIES_BY_LANG[lang]
    cat_labels={k:l for k,l in cats[1:]}
    cat_labels['autres']=OTHER_CAT_LABEL[lang]
    seen_cats={k for k,_ in cats[1:]}
    pool=[]
    for v in videos:
        if lang=='ar' and not is_arabic_video(v):continue
        src=safe_video_source(v,prefix)
        if not src:continue
        pool.append((v,src))
    if lang=='ar':
        tx={
            'page_title':'مكتبة الفيديوهات 9/16 | معهد الإحسان لتعليم القرآن',
            'page_desc':'مقاطع مرئية قصيرة عمودية 9/16 في علوم القرآن والقراءات والتزكية والسيرة، وكتب المعهد بالفيديو مجانًا وبدون إعلانات أو ملفات تعريف ارتباط.',
            'eyebrow':'مكتبة مرئية · صيغة عمودية 9/16',
            'spot_eyebrow':'مختار لك · عرض مميز',
            'watch':'تشغيل الفيديو',
            'read_book':'استعراض الكتاب',
            'share':'مشاركة',
            'all':'الكل',
            'filter_aria':'تصفية الفيديوهات حسب الموضوع',
            'search_sr':'ابحث عن فيديو',
            'search_ph':'ابحث عن فيديو أو كتاب…',
            'count_init':lambda n:f'{n} {"فيديوهات متاحة" if n>1 else "فيديو متاح"}',
            'count_res':lambda n:f'{n} {"نتائج" if n>1 else "نتيجة"}',
            'empty1':'لا يوجد فيديو يطابق هذا البحث.',
            'empty2':'جرّب كلمة أخرى أو اختر «الكل».',
            'row_empty':'ستُضاف فيديوهات جديدة قريبًا إن شاء الله.',
            'prev_row':'تمرير لليمين',
            'next_row':'تمرير لليسار',
            'close':'إغلاق المشغل',
            'prev':'السابق',
            'next':'التالي',
            'dl':'↓ تحميل MP4',
            'yt_open':'فتح على يوتيوب ↗',
            'views':'مشاهدة',
            'book_badge':'كتاب',
            'audio_tag':'صوتي متاح',
            'book_assoc':'الكتاب المرتبط',
            'read_pdf':'اقرأ الكتاب / PDF',
            'yt_tag':'يوتيوب',
            'no_cookie':'تشغيل عند الطلب · بدون ملفات تعريف ارتباط',
            'publisher':'معهد الإحسان لتعليم القرآن',
        }
    elif lang=='en':
        tx={
            'page_title':'9:16 Video Library | Al-Ihsan Institute',
            'page_desc':'Short vertical 9:16 videos on Quranic sciences, spirituality, history, fiqh and education, plus books in video format — free and ad-free.',
            'eyebrow':'Video Library · Vertical 9:16',
            'spot_eyebrow':'Featured pick',
            'watch':'Watch now',
            'read_book':'View book',
            'share':'Share',
            'all':'All videos',
            'filter_aria':'Filter videos by topic',
            'search_sr':'Search for a video',
            'search_ph':'Search a video or book…',
            'count_init':lambda n:f'{n} video{"s" if n>1 else ""} available',
            'count_res':lambda n:f'{n} result{"s" if n>1 else ""}',
            'empty1':'No videos match this search.',
            'empty2':'Try another keyword or select “All videos”.',
            'row_empty':'New videos will be added soon.',
            'prev_row':'Scroll left',
            'next_row':'Scroll right',
            'close':'Close player',
            'prev':'Previous',
            'next':'Next',
            'dl':'↓ Download MP4',
            'yt_open':'Open on YouTube ↗',
            'views':'views',
            'book_badge':'Book',
            'audio_tag':'Audio available',
            'book_assoc':'Linked book',
            'read_pdf':'Open book / PDF',
            'yt_tag':'YouTube',
            'no_cookie':'Load on click · 0 cookies',
            'publisher':'Al-Ihsan Institute',
        }
    else:
        tx={
            'page_title':'Vidéothèque 9/16 | Institut de l’Excellence',
            'page_desc':'Vidéos courtes verticales au format 9/16 : sciences du Coran, spiritualité, histoire, fiqh, éducation et livres en vidéo — accès libre, sans publicité ni cookie.',
            'eyebrow':'Vidéothèque · Format vertical 9/16',
            'spot_eyebrow':'À la une',
            'watch':'Regarder',
            'read_book':'Voir le livre',
            'share':'Partager',
            'all':'Tout',
            'filter_aria':'Filtrer les vidéos par thématique',
            'search_sr':'Rechercher une vidéo',
            'search_ph':'Rechercher une vidéo ou un livre…',
            'count_init':lambda n:f'{n} vidéo{"s" if n>1 else ""} disponible{"s" if n>1 else ""}',
            'count_res':lambda n:f'{n} résultat{"s" if n>1 else ""}',
            'empty1':'Aucune vidéo ne correspond à cette recherche.',
            'empty2':'Essayez un autre mot ou sélectionnez « Tout ».',
            'row_empty':'De nouvelles vidéos seront ajoutées très bientôt.',
            'prev_row':'Défiler à gauche',
            'next_row':'Défiler à droite',
            'close':'Fermer le lecteur',
            'prev':'Précédente',
            'next':'Suivante',
            'dl':'↓ Télécharger MP4',
            'yt_open':'Ouvrir sur YouTube ↗',
            'views':'vues',
            'book_badge':'Livre',
            'audio_tag':'Audio dispo',
            'book_assoc':'Ouvrage associé',
            'read_pdf':'Lire le livre / PDF',
            'yt_tag':'YouTube',
            'no_cookie':'Chargement au clic · 0 cookie',
            'publisher':'Institut de l’Excellence',
        }
    payload_items=[]
    for v,src in pool:
        slug=v['slug']
        raw_cat=str(v.get('categorie_id') or 'autres')
        cat_id=raw_cat if raw_cat in seen_cats else 'autres'
        poster=resolve_video_poster(v,prefix)
        lslug=str(v.get('livre_slug') or '').strip()
        linked=books_by_slug.get(lslug) if lslug else None
        book_obj=None
        if linked:
            book_obj={
                'slug':linked['slug'],
                'titre':linked['titre'],
                'cover':prefix+linked['cover'],
                'url':f"{prefix}livres/{linked['slug']}/",
                'hasAudio':bool(safe_audio_meta(linked)),
                'pages':linked.get('pages',0),
            }
        is_ar_t=any('\u0600'<=c<='\u06ff' for c in str(v.get('titre','')))
        payload_items.append({
            'slug':slug,
            'titre':v.get('titre',''),
            'accroche':v.get('accroche',''),
            'description':v.get('description',''),
            'catId':cat_id,
            'catLabel':cat_labels.get(cat_id,OTHER_CAT_LABEL[lang]),
            'langue':v.get('langue',''),
            'duree':v.get('duree',''),
            'dureeSec':int(v.get('duree_sec') or 0),
            'date':v.get('date',''),
            'kind':src['kind'],
            'src':src['src'],
            'rawSrc':src['raw_src'],
            'ytId':src['yt_id'],
            'poster':poster,
            'isArTitle':is_ar_t,
            'featured':bool(v.get('mise_en_avant')),
            'book':book_obj,
            'search':' '.join([
                str(v.get('titre','')),
                str(v.get('accroche','')),
                str(v.get('description','')),
                cat_labels.get(cat_id,''),
                str(v.get('langue','')),
                linked['titre'] if linked else '',
                linked.get('auteur','') if linked else '',
            ]),
        })

    def render_card(it,playlist_key):
        dir_attr=' dir="rtl"' if it['isArTitle'] else ' dir="ltr"'
        badges=[]
        if it['duree']:badges.append(f'<span class="vf-dur">{h(it["duree"])}</span>')
        if it['book']:badges.append(f'<span class="vf-book-tag">✦ {h(tx["book_badge"])}</span>')
        elif it['kind']=='youtube':badges.append(f'<span class="vf-yt-tag">{h(tx["yt_tag"])}</span>')
        badges_html=''.join(badges)
        meta_sub=f"{h(it['catLabel'])}"+(f" · {h(it['langue'])}" if it['langue'] else '')
        return (
            f'<button type="button" class="vf-card" data-video-open="{h(it["slug"])}" data-playlist="{h(playlist_key)}" '
            f'aria-label="{h(tx["watch"])} : {h(it["titre"])}">'
            f'<img class="vf-card-img" src="{h(it["poster"])}" alt="{h(it["titre"])}" loading="lazy">'
            f'<span class="vf-card-top">{badges_html}</span>'
            f'<span class="vf-card-play" aria-hidden="true"><span>▶</span></span>'
            f'<span class="vf-card-scrim"><strong class="vf-card-title"{dir_attr}>{h(it["titre"])}</strong>'
            f'<span class="vf-card-meta">{meta_sub}</span></span></button>'
        )

    rows=[]
    book_vids=[it for it in payload_items if it['book']]
    if book_vids:
        rows.append(('livres',BOOK_VIDEO_ROW_LABEL[lang],book_vids))
    for key,label in cats[1:]:
        items_in_cat=[it for it in payload_items if it['catId']==key]
        if items_in_cat:
            rows.append((key,label,items_in_cat))
    other_items=[it for it in payload_items if it['catId']=='autres']
    if other_items:
        rows.append(('autres',OTHER_CAT_LABEL[lang],other_items))

    filter_pills=[f'<button type="button" class="vf-pill" data-vfilter="tout" aria-pressed="true">{h(tx["all"])}</button>']
    if book_vids:
        filter_pills.append(f'<button type="button" class="vf-pill" data-vfilter="livres" aria-pressed="false">✦ {h(BOOK_VIDEO_ROW_LABEL[lang])}</button>')
    for key,label in cats[1:]:
        if any(it['catId']==key for it in payload_items):
            filter_pills.append(f'<button type="button" class="vf-pill" data-vfilter="{h(key)}" aria-pressed="false">{h(label)}</button>')
    if other_items:
        filter_pills.append(f'<button type="button" class="vf-pill" data-vfilter="autres" aria-pressed="false">{h(OTHER_CAT_LABEL[lang])}</button>')

    spotlight=next((it for it in payload_items if it['featured']),payload_items[0] if payload_items else None)
    if spotlight:
        sp_dir=' dir="rtl"' if spotlight['isArTitle'] else ' dir="ltr"'
        sp_book_btn=f'<a class="btn btn-ghost-light" href="{h(spotlight["book"]["url"])}">{h(tx["read_book"])}</a>' if spotlight['book'] else ''
        sp_meta=[f'<span>{h(spotlight["catLabel"])}</span>']
        if spotlight['duree']:sp_meta.append(f'<span>{h(spotlight["duree"])}</span>')
        if spotlight['langue']:sp_meta.append(f'<span>{h(spotlight["langue"])}</span>')
        if spotlight['book']:sp_meta.append(f'<span class="vf-hero-book-pill">✦ {h(tx["book_badge"])}</span>')
        hero_html=f'''<section class="vf-hero"><div class="container vf-hero-grid"><div class="vf-hero-copy"><span class="eyebrow">{h(tx['eyebrow'])}</span><p class="vf-spot-label">◈ {h(tx['spot_eyebrow'])}</p><h1 class="vf-hero-title"{sp_dir}>{h(spotlight['titre'])}</h1><p class="vf-hero-desc"{sp_dir}>{h(spotlight['accroche'] or spotlight['description'])}</p><div class="vf-hero-meta">{''.join(sp_meta)}</div><div class="vf-hero-actions"><button type="button" class="btn btn-gold" data-video-open="{h(spotlight['slug'])}" data-playlist="all"><span aria-hidden="true">▶</span> {h(tx['watch'])}</button>{sp_book_btn}<button type="button" class="btn btn-ghost-light" data-share data-title="{h(spotlight['titre'])}">{h(tx['share'])}</button></div></div><div class="vf-hero-poster-wrap"><button type="button" class="vf-hero-poster" data-video-open="{h(spotlight['slug'])}" data-playlist="all" aria-label="{h(tx['watch'])} : {h(spotlight['titre'])}"><img src="{h(spotlight['poster'])}" alt="{h(spotlight['titre'])}" loading="eager"><span class="vf-hero-poster-overlay"><span class="video-play-circle" aria-hidden="true">▶</span></span></button></div></div></section>'''
    else:
        hero_html=f'''<section class="vf-hero"><div class="container"><span class="eyebrow">{h(tx['eyebrow'])}</span><h1 class="vf-hero-title">{h(tx['page_title'].split('|')[0].strip())}</h1><p class="vf-hero-desc">{h(tx['row_empty'])}</p></div></section>'''

    def fmt_row_count(c):
        if lang=='ar':return f'{c} {"فيديوهات" if c>1 else "فيديو"}'
        if lang=='en':return f'{c} video{"s" if c>1 else ""}'
        return f'{c} vidéo{"s" if c>1 else ""}'

    prev_arrow='→' if lang=='ar' else '←'
    next_arrow='←' if lang=='ar' else '→'
    rows_html=''.join(
        f'<section class="vf-row" data-vrow="{h(rkey)}">'
        f'<div class="vf-row-head"><div class="vf-row-title-wrap"><h2 class="vf-row-title serif">{h(rlabel)}</h2><span class="vf-row-count">{fmt_row_count(len(ritems))}</span></div>'
        f'<div class="vf-row-arrows"><button type="button" class="vf-scroll-btn" data-vscroll="-1" aria-label="{h(tx["prev_row"])}">{prev_arrow}</button>'
        f'<button type="button" class="vf-scroll-btn" data-vscroll="1" aria-label="{h(tx["next_row"])}">{next_arrow}</button></div></div>'
        f'<div class="vf-track" tabindex="0" role="region" aria-label="{h(rlabel)}">{"".join(render_card(it,rkey) for it in ritems)}</div></section>'
        for rkey,rlabel,ritems in rows
    )

    playlists={'all':[it['slug'] for it in payload_items]}
    for rkey,_,ritems in rows:
        playlists[rkey]=[it['slug'] for it in ritems]
    data_payload={'lang':lang,'items':payload_items,'playlists':playlists,'i18n':{
        'watch':tx['watch'],'views':tx['views'],'audioTag':tx['audio_tag'],'bookAssoc':tx['book_assoc'],
        'readPdf':tx['read_pdf'],'dl':tx['dl'],'ytOpen':tx['yt_open'],'noCookie':tx['no_cookie'],
        'countRes':('فيديو' if lang=='ar' else ('results' if lang=='en' else 'résultats')),
        'countOne':('نتيجة واحدة' if lang=='ar' else ('1 result' if lang=='en' else '1 résultat')),
        'countMany':('{n} نتائج' if lang=='ar' else ('{n} results' if lang=='en' else '{n} résultats')),
        'countInitMany':('{n} فيديوهات متاحة' if lang=='ar' else ('{n} videos available' if lang=='en' else '{n} vidéos disponibles')),
        'countInitOne':('فيديو واحد متاح' if lang=='ar' else ('1 video available' if lang=='en' else '1 vidéo disponible')),
    }}
    data_json=json.dumps(data_payload,ensure_ascii=False).replace('</','<\\/')

    content=f'''<main id="main" data-videos-app>
{hero_html}
<section class="vf-catalog"><div class="container">
<div class="vf-toolbar"><div class="vf-filters" role="group" aria-label="{h(tx['filter_aria'])}">{''.join(filter_pills)}</div><label class="vf-search" for="video-search"><span aria-hidden="true">⌕</span><span class="sr-only">{h(tx['search_sr'])}</span><input id="video-search" type="search" placeholder="{h(tx['search_ph'])}" autocomplete="off"></label></div>
<p class="vf-results-count" id="video-results-count" role="status" aria-live="polite">{h(tx['count_init'](len(payload_items)))}</p>
<div class="vf-rows" id="video-rows">{rows_html}</div>
<div class="vf-results-grid" id="video-results-grid" hidden></div>
<div class="vf-empty" id="video-empty"{' hidden' if payload_items else ''}><p>{h(tx['empty1'] if payload_items else tx['row_empty'])}</p>{f"<p>{h(tx['empty2'])}</p>" if payload_items else ''}</div>
</div></section>
<div class="vf-modal" id="video-modal" role="dialog" aria-modal="true" aria-labelledby="vf-modal-title" hidden>
<div class="vf-modal-backdrop" data-vf-close></div>
<div class="vf-modal-dialog">
<button type="button" class="vf-modal-close" data-vf-close aria-label="{h(tx['close'])}">✕</button>
<div class="vf-modal-media"><div class="vf-stage" id="vf-stage"></div></div>
<div class="vf-modal-info">
<span class="eyebrow" id="vf-modal-cat"></span>
<h2 class="vf-modal-title" id="vf-modal-title"></h2>
<p class="vf-modal-desc" id="vf-modal-desc"></p>
<div class="vf-modal-meta"><span id="vf-modal-dur" hidden></span><span id="vf-modal-lang" hidden></span><span id="vf-modal-views" hidden>◈ <strong data-vf-view-count>—</strong> {h(tx['views'])}</span></div>
<div class="vf-modal-book" id="vf-modal-book" hidden>
<img id="vf-modal-book-cover" src="" alt="" loading="lazy">
<div class="vf-modal-book-body"><span class="vf-modal-book-label">{h(tx['book_assoc'])}</span><strong id="vf-modal-book-title"></strong><span class="vf-modal-book-audio" id="vf-modal-book-audio" hidden>🎧 {h(tx['audio_tag'])}</span><a class="btn btn-gold vf-modal-book-cta" id="vf-modal-book-link" href="#">{h(tx['read_pdf'])}</a></div>
</div>
<div class="vf-modal-actions">
<a class="btn btn-ghost-light" id="vf-modal-dl" href="#" download hidden>{h(tx['dl'])}</a>
<a class="btn btn-ghost-light" id="vf-modal-yt" href="#" target="_blank" rel="noopener" hidden>{h(tx['yt_open'])}</a>
<button type="button" class="btn btn-ghost-light" id="vf-modal-share">{h(tx['share'])}</button>
</div>
<div class="vf-modal-nav">
<button type="button" class="vf-nav-btn" id="vf-prev-btn">{prev_arrow} {h(tx['prev'])}</button>
<button type="button" class="vf-nav-btn" id="vf-next-btn">{h(tx['next'])} {next_arrow}</button>
</div>
<p class="vf-modal-note">{h(tx['no_cookie'])}</p>
</div></div></div>
<script type="application/json" id="videos-data">{data_json}</script>
</main>'''
    ld_items=[]
    for idx,it in enumerate(payload_items,1):
        vo={'@type':'VideoObject','name':it['titre'],'description':it['description'] or it['accroche'] or it['titre'],'thumbnailUrl':absolute(it['poster'].replace(prefix,'/')) if not it['poster'].startswith('https://') else it['poster'],'inLanguage':'ar' if it['isArTitle'] else ('en' if lang=='en' else 'fr'),'publisher':{'@type':'Organization','name':tx['publisher']}}
        if it['date']:vo['uploadDate']=f"{it['date']}-01"
        if it['dureeSec']:vo['duration']=iso_duration(it['dureeSec'])
        if it['kind']=='mp4':vo['contentUrl']=it['rawSrc'] if it['rawSrc'].startswith('https://') else absolute('/'+it['rawSrc'])
        else:vo['embedUrl']=f"https://www.youtube-nocookie.com/embed/{it['ytId']}"
        ld_items.append({'@type':'ListItem','position':idx,'item':vo})
    schema={'@context':'https://schema.org','@type':'ItemList','name':tx['page_title'],'itemListElement':ld_items}
    schema_tag='<script type="application/ld+json">'+json.dumps(schema,ensure_ascii=False).replace('</','<\\/')+'</script>'
    out.parent.mkdir(parents=True,exist_ok=True)
    page=shell(tx['page_title'],tx['page_desc'],url,f'assets/img/partage/videos-{lang}.jpg',content,prefix,lang,VIDEOS_ALTERNATES,body_class='page-videos',section='videos').replace('</head>',schema_tag+'</head>')
    out.write_text(page,encoding='utf-8')

for hl in ('fr','en','ar'):
    build_videos_page(hl)

for b in books:
    slug=b['slug'];prefix='../../'
    others=[x for x in books if x['slug']!=slug][:3]
    other_html=''.join(f'<a class="other-mini" href="../{h(x["slug"])}/"><img src="{prefix}{h(x["cover"])}" alt="" loading="lazy"><span><strong>{h(x["titre"])}</strong><span>{h(x["collection"])}</span></span></a>' for x in others)
    author_meta=f'<span>{h(b["auteur"])}</span>' if b.get('auteur') else ''
    share_url=absolute(f'/livres/{slug}/')
    wa_text=quote(f"{b['titre']} — {share_url}" if share_url.startswith('http') else b['titre'])
    ar=is_arabic_book(b)
    lang='ar' if ar else 'fr'
    paid=is_paid(b)
    linked_vid=videos_by_book.get(slug)
    yt_url=(b.get('lien_youtube') or '').strip()
    mp4_url=(b.get('video_mp4') or '').strip()
    mp4_fmt=(b.get('video_format') or 'short').strip()
    if not mp4_url and not yt_url and linked_vid:
        lv_src=safe_video_source(linked_vid)
        if lv_src and lv_src['kind']=='mp4':
            mp4_url=lv_src['raw_src']
            mp4_fmt='short'
        elif lv_src and lv_src['kind']=='youtube':
            yt_url=lv_src['raw_src']
    yt_id,yt_fmt=extract_yt_info(yt_url)
    mp4_src=(mp4_url if mp4_url.startswith('https://') else prefix+mp4_url) if mp4_url else ''
    audio=safe_audio_meta(b,prefix)
    audio_section=audio_section_html(b,slug,prefix,ar,audio)
    if ar:
        audio_btn='<a class="btn btn-audio-hero" href="#ecouter-livre" data-audio-jump><span class="audio-dot" aria-hidden="true">🎧</span> استمع للكتاب</a>' if audio else ''
        if mp4_src:
            yt_btn='<a class="btn btn-outline" href="#apercu-video" data-book-video-jump>▶ شاهد الفيديو التعريفي</a>'
            yt_section=f'<div class="book-video-box" id="apercu-video"><div class="book-video-info"><span class="eyebrow">عرض مرئي للكتاب · بدون موسيقى</span><h2>شاهد تقديم الكتاب بالفيديو</h2><p>مقطع تعريفي يستعرض فكرة الكتاب وأهم محاوره بتعليق صوتي واضح باللغة العربية الفصحى، بدون موسيقى وبدون ملفات تعريف ارتباط.</p><div class="detail-actions"><button type="button" class="btn btn-gold" data-book-video-jump><span aria-hidden="true">▶</span> تشغيل الفيديو</button><a class="btn btn-ghost-light" href="{h(mp4_src)}" download="{h(slug)}-presentation.mp4">↓ تحميل الفيديو (MP4)</a></div></div><div class="book-yt-stage {h(mp4_fmt)}" data-book-video-stage data-src="{h(mp4_src)}" data-poster="{prefix}{h(b["cover"])}"><button type="button" class="book-yt-facade" data-book-video-trigger aria-label="تشغيل الفيديو التعريفي لكتاب {h(b["titre"])}"><img src="{prefix}{h(b["cover"])}" alt="معاينة الفيديو — {h(b["titre"])}" loading="lazy"><span class="book-yt-overlay"><span class="video-play-circle" aria-hidden="true">▶</span><span class="book-yt-label">تشغيل الفيديو التعريفي</span></span></button><video class="video-player" data-book-video-el controls playsinline preload="none" hidden></video></div></div>'
        else:
            yt_btn=(f'<a class="btn btn-outline" href="#apercu-video" data-yt-jump>▶ عرض الفيديو</a>' if yt_id else (f'<a class="btn btn-outline" href="{h(yt_url)}" target="_blank" rel="noopener">▶ عرض الفيديو ↗</a>' if yt_url else ''))
            yt_section=(f'<div class="book-video-box" id="apercu-video"><div class="book-video-info"><span class="eyebrow">عرض مرئي للكتاب</span><h2>شاهد تقديم الكتاب بالفيديو</h2><p>مقطع تعريفي سريع يستعرض فكرة الكتاب وأهم محاوره. لا يتم تحميل مشغل يوتيوب إلا عند النقر حفاظًا على خصوصيتك.</p><a class="btn btn-outline" href="{h(yt_url)}" target="_blank" rel="noopener">فتح على يوتيوب <span aria-hidden="true">↗</span></a></div><div class="book-yt-stage {yt_fmt}" data-yt-stage data-yt-id="{h(yt_id)}" data-yt-title="{h(b["titre"])}"><button type="button" class="book-yt-facade" data-yt-trigger aria-label="تشغيل الفيديو التعريفي"><img src="{prefix}{h(b["cover"])}" alt="" loading="lazy"><span class="book-yt-overlay"><span class="video-play-circle" aria-hidden="true">▶</span><span>تشغيل الفيديو</span></span></button></div></div>' if yt_id else '')
        price_meta=f"<span><strong>{h(b.get('prix') or 'مدفوع')}</strong> · إصدار مدفوع</span>" if paid else '<span><strong>مجاني</strong> · وصول مفتوح</span>'
        if paid:
            buy_btn=f'<a class="btn btn-primary" href="{h(b["lien_achat"])}" target="_blank" rel="noopener">اطلب / اشترِ <span aria-hidden="true">↗</span></a>' if b.get('lien_achat') else '<span class="btn btn-primary" aria-disabled="true">إصدار مدفوع</span>'
            sample_btn=f'<a class="btn btn-outline" href="{prefix}{h(b["extrait_pdf"])}" target="_blank" rel="noopener">اقرأ مقتطفًا</a>' if b.get('extrait_pdf') else ''
            action_btns=f'{buy_btn}{sample_btn}{audio_btn}{yt_btn}'
            note_txt='إصدار مدفوع محمي بحقوق النشر.'
            dl_meta=''
        else:
            amazon_url=b.get('lien_amazon') or b.get('lien_achat') or ''
            amazon_btn=f'<a class="btn btn-outline" href="{h(amazon_url)}" target="_blank" rel="noopener">طلب النسخة الورقية (أمازون) <span aria-hidden="true">↗</span></a>' if amazon_url else ''
            action_btns=f'<a class="btn btn-primary" href="{prefix}{h(b["pdf"])}" target="_blank" rel="noopener" data-dl-trigger="{h(slug)}">اقرأ مجانًا <span aria-hidden="true">↗</span></a>{audio_btn}<a class="btn btn-outline" href="{prefix}{h(b["pdf"])}" download="{h(slug)}.pdf" data-dl-trigger="{h(slug)}">↓ تحميل PDF</a>{amazon_btn}{yt_btn}'
            note_txt='لا يتطلب تسجيلًا ولا دفعًا. العمل محمي بحقوق النشر.'
            dl_meta=f'<span data-dl-counter="{h(slug)}" data-dl-ns="institut-excellence-v1"><strong data-dl-count>—</strong> تحميل</span>'
        details=f'''<main id="main"><section class="detail"><div class="container"><a class="back-link" href="../../ar/index.html#catalogue"><span aria-hidden="true">→</span> العودة إلى الفهرس</a><div class="detail-grid"><div class="detail-image"><img src="{prefix}{h(b['cover'])}" alt="غلاف كتاب {h(b['titre'])}"></div><div class="detail-info"><span class="eyebrow">{h(b['collection'])}</span><h1 class="detail-title">{h(b['titre'])}</h1><p class="detail-lead">{h(b['accroche'])}</p><p class="detail-description">{h(b['description'])}</p><div class="detail-meta">{price_meta}{author_meta}<span>{b['pages']} صفحة</span><span>{h(b['date'])}</span><span>PDF</span>{dl_meta}</div><div class="detail-actions">{action_btns}<a class="btn btn-outline" href="https://wa.me/?text={wa_text}" target="_blank" rel="noopener">واتساب</a><button type="button" class="btn btn-outline" data-share data-title="{h(b['titre'])}">مشاركة</button></div><p class="detail-note">{note_txt}</p></div></div>{audio_section}{yt_section}</div></section><section class="other-books"><div class="container"><span class="eyebrow">تصفّح المزيد</span><h2>إصدارات أخرى للقراءة</h2><div class="other-grid">{other_html}</div></div></section></main>'''
        publisher_name='معهد الإحسان لتعليم القرآن'
        page_title=f"{b['titre']} | معهد الإحسان لتعليم القرآن"
    else:
        audio_btn='<a class="btn btn-audio-hero" href="#ecouter-livre" data-audio-jump><span class="audio-dot" aria-hidden="true">🎧</span> Écouter le livre</a>' if audio else ''
        if mp4_src:
            yt_btn='<a class="btn btn-video-hero" href="#apercu-video" data-book-video-jump><span class="play-dot" aria-hidden="true">▶</span> Présentation vidéo</a>'
            yt_section=f'<div class="book-video-box" id="apercu-video"><div class="book-video-info"><span class="eyebrow">Présentation vidéo · Sans musique</span><h2 class="serif">Découvrir l’ouvrage en vidéo</h2><p>Un aperçu des enseignements clés de ce livre avec voix off dédiée, sans musique et sans cookie tiers.</p><div class="detail-actions"><button type="button" class="btn btn-gold" data-book-video-jump><span aria-hidden="true">▶</span> Lancer la vidéo</button><a class="btn btn-ghost-light" href="{h(mp4_src)}" download="{h(slug)}-presentation.mp4">↓ Télécharger (MP4)</a></div></div><div class="book-yt-stage {h(mp4_fmt)}" data-book-video-stage data-src="{h(mp4_src)}" data-poster="{prefix}{h(b["cover"])}"><button type="button" class="book-yt-facade" data-book-video-trigger aria-label="Lancer la présentation vidéo de {h(b["titre"])}"><img src="{prefix}{h(b["cover"])}" alt="Aperçu vidéo — {h(b["titre"])}" loading="lazy"><span class="book-yt-overlay"><span class="video-play-circle" aria-hidden="true">▶</span><span class="book-yt-label">Lancer la vidéo</span></span></button><video class="video-player" data-book-video-el controls playsinline preload="none" hidden></video></div></div>'
        else:
            yt_btn=(f'<a class="btn btn-video-hero" href="#apercu-video" data-yt-jump><span class="play-dot" aria-hidden="true">▶</span> Présentation vidéo</a>' if yt_id else (f'<a class="btn btn-video-hero" href="{h(yt_url)}" target="_blank" rel="noopener"><span class="play-dot" aria-hidden="true">▶</span> Présentation vidéo ↗</a>' if yt_url else ''))
            yt_section=(f'<div class="book-video-box" id="apercu-video"><div class="book-video-info"><span class="eyebrow">Présentation vidéo · Aperçu de l’ouvrage</span><h2 class="serif">Découvrir l’ouvrage en vidéo</h2><p>Un aperçu rapide des enseignements clés de ce livre. Le lecteur vidéo (sans cookie publicitaire) ne se charge qu’au clic pour respecter votre vie privée.</p><div class="detail-actions"><button type="button" class="btn btn-gold" data-yt-jump><span aria-hidden="true">▶</span> Regarder la vidéo</button><a class="btn btn-ghost-light" href="{h(yt_url)}" target="_blank" rel="noopener">Ouvrir sur YouTube <span aria-hidden="true">↗</span></a></div></div><div class="book-yt-stage {yt_fmt}" data-yt-stage data-yt-id="{h(yt_id)}" data-yt-title="{h(b["titre"])}"><button type="button" class="book-yt-facade" data-yt-trigger aria-label="Lancer la présentation vidéo de {h(b["titre"])}"><img src="{prefix}{h(b["cover"])}" alt="Aperçu vidéo — {h(b["titre"])}" loading="lazy"><span class="book-yt-overlay"><span class="video-play-circle" aria-hidden="true">▶</span><span class="book-yt-label">Lancer l’aperçu vidéo</span></span></button></div></div>' if yt_id else '')
        price_meta=f"<span><strong>{h(b.get('prix') or 'Payant')}</strong> · Édition payante</span>" if paid else '<span><strong>Gratuit</strong> · Accès libre</span>'
        if paid:
            buy_btn=f'<a class="btn btn-primary" href="{h(b["lien_achat"])}" target="_blank" rel="noopener">Commander / Acheter <span aria-hidden="true">↗</span></a>' if b.get('lien_achat') else '<span class="btn btn-primary" aria-disabled="true">Édition payante</span>'
            sample_btn=f'<a class="btn btn-outline" href="{prefix}{h(b["extrait_pdf"])}" target="_blank" rel="noopener">Lire un extrait</a>' if b.get('extrait_pdf') else ''
            action_btns=f'{buy_btn}{sample_btn}{audio_btn}{yt_btn}'
            note_txt='Ouvrage payant protégé par le droit d’auteur.'
            dl_meta=''
        else:
            amazon_url=b.get('lien_amazon') or b.get('lien_achat') or ''
            amazon_label=f'Commander en broché ({h(b["prix_broche"])})' if b.get('prix_broche') else 'Commander en broché (Amazon)'
            amazon_btn=f'<a class="btn btn-outline" href="{h(amazon_url)}" target="_blank" rel="noopener">{amazon_label} <span aria-hidden="true">↗</span></a>' if amazon_url else ''
            action_btns=f'<a class="btn btn-primary" href="{prefix}{h(b["pdf"])}" target="_blank" rel="noopener" data-dl-trigger="{h(slug)}">Lire gratuitement <span aria-hidden="true">↗</span></a>{audio_btn}<a class="btn btn-outline" href="{prefix}{h(b["pdf"])}" download="{h(slug)}.pdf" data-dl-trigger="{h(slug)}">↓ Télécharger le PDF</a>{amazon_btn}{yt_btn}'
            note_txt='Aucune inscription et aucun paiement requis. Œuvre protégée par le droit d’auteur.'
            dl_meta=f'<span data-dl-counter="{h(slug)}" data-dl-ns="institut-excellence-v1"><strong data-dl-count>—</strong> téléchargements</span>'
        details=f'''<main id="main"><section class="detail"><div class="container"><a class="back-link" href="../../index.html#catalogue"><span aria-hidden="true">←</span> Retour au catalogue</a><div class="detail-grid"><div class="detail-image"><img src="{prefix}{h(b['cover'])}" alt="Couverture de {h(b['titre'])}"></div><div class="detail-info"><span class="eyebrow">{h(b['collection'])}</span><h1 class="detail-title">{h(b['titre'])}</h1><p class="detail-lead">{h(b['accroche'])}</p><p class="detail-description">{h(b['description'])}</p><div class="detail-meta">{price_meta}{author_meta}<span>{b['pages']} pages</span><span>{h(b['date'])}</span><span>PDF</span>{dl_meta}</div><div class="detail-actions">{action_btns}<a class="btn btn-outline" href="https://wa.me/?text={wa_text}" target="_blank" rel="noopener">WhatsApp</a><button type="button" class="btn btn-outline" data-share data-title="{h(b['titre'])}">Partager</button></div><p class="detail-note">{note_txt}</p></div></div>{audio_section}{yt_section}</div></section><section class="other-books"><div class="container"><span class="eyebrow">Poursuivre la découverte</span><h2>D’autres ouvrages à lire</h2><div class="other-grid">{other_html}</div></div></section></main>'''
        publisher_name='Institut de l’Excellence'
        page_title=f"{b['titre']} | Institut de l’Excellence"
    # Schema.org JSON-LD helps search engines describe book pages.
    schema={'@context':'https://schema.org','@type':'Book','name':b['titre'],'description':b['description'],'inLanguage':'ar' if ar else b.get('langue','fr'),'numberOfPages':b['pages'],'bookFormat':'https://schema.org/EBook','isAccessibleForFree':not paid,'publisher':{'@type':'Organization','name':publisher_name},'image':absolute('/'+b['cover'])}
    if b.get('auteur'):schema['author']={'@type':'Person','name':b['auteur']}
    if audio:
        audio_ld={'@type':'AudioObject','name':f"{b['titre']} (Audio)",'contentUrl':audio['raw_url'] if audio['raw_url'].startswith('https://') else absolute('/'+audio['raw_url']),'encodingFormat':'audio/mpeg','inLanguage':audio['langue'] or ('ar' if ar else 'fr')}
        if audio['duree_sec']:audio_ld['duration']=iso_duration(audio['duree_sec'])
        schema['associatedMedia']=audio_ld
    schema_tag='<script type="application/ld+json">'+json.dumps(schema,ensure_ascii=False).replace('</','<\\/')+'</script>'
    p=ROOT/'livres'/slug;p.mkdir(parents=True,exist_ok=True)
    page=shell(page_title,b['description'],f'/livres/{slug}/',f'assets/img/partage/{slug}.jpg',details,prefix,lang).replace('</head>',schema_tag+'</head>')
    (p/'index.html').write_text(page,encoding='utf-8')

offline_content='''<main id="main" class="offline-main"><section class="section"><div class="container"><div class="offline-card"><img src="assets/img/icons/icon-192.png" alt="Institut de l’Excellence" width="76" height="76"><span class="eyebrow">Mode hors connexion · Offline · دون اتصال</span><h1 class="serif">Connexion momentanément indisponible</h1><p>Cette page n’a pas encore été mise en cache sur votre appareil. Vérifiez votre connexion Internet puis réessayez.</p><p class="offline-en">You appear to be offline and this page is not cached yet. Check your connection and try again.</p><p class="offline-ar" dir="rtl" lang="ar">يبدو أنك غير متصل بالإنترنت حاليًا وهذه الصفحة غير محفوظة بعد. تحقّق من الاتصال ثم أعد المحاولة.</p><div class="offline-actions"><button type="button" class="btn btn-primary" onclick="location.reload()">Réessayer / Retry</button><a class="btn btn-outline" href="/">Accueil / Home</a></div></div></div></section></main>'''
(ROOT/'offline.html').write_text(shell('Hors connexion — Institut de l’Excellence','Page hors connexion de l’application Institut de l’Excellence.','/offline.html','assets/img/partage/institut-excellence.jpg',offline_content,'','fr'),encoding='utf-8')

manifest_data={
    'id':'/',
    'name':'Institut de l’Excellence — Maison d’édition',
    'short_name':'Institut Excellence',
    'description':'Bibliothèque gratuite des ouvrages, livres audio et vidéos de l’Institut de l’Excellence.',
    'lang':'fr',
    'dir':'auto',
    'start_url':'/?source=pwa',
    'scope':'/',
    'display':'standalone',
    'display_override':['standalone','minimal-ui'],
    'orientation':'any',
    'background_color':'#faf8f2',
    'theme_color':'#163b33',
    'categories':['books','education'],
    'icons':[
        {'src':'assets/img/icons/icon-192.png','sizes':'192x192','type':'image/png','purpose':'any'},
        {'src':'assets/img/icons/icon-512.png','sizes':'512x512','type':'image/png','purpose':'any'},
        {'src':'assets/img/icons/icon-maskable-192.png','sizes':'192x192','type':'image/png','purpose':'maskable'},
        {'src':'assets/img/icons/icon-maskable-512.png','sizes':'512x512','type':'image/png','purpose':'maskable'},
        {'src':'assets/img/favicon.svg','sizes':'any','type':'image/svg+xml','purpose':'any'},
    ],
    'shortcuts':[
        {'name':'Catalogue des ouvrages','short_name':'Ouvrages','url':'/#catalogue','icons':[{'src':'assets/img/icons/icon-192.png','sizes':'192x192','type':'image/png'}]},
        {'name':'Vidéothèque 9/16','short_name':'Vidéos','url':'/videos/','icons':[{'src':'assets/img/icons/icon-192.png','sizes':'192x192','type':'image/png'}]},
        {'name':'المكتبة العربية','short_name':'العربية','url':'/ar/','icons':[{'src':'assets/img/icons/icon-192.png','sizes':'192x192','type':'image/png'}]},
    ],
}
(ROOT/'manifest.webmanifest').write_text(json.dumps(manifest_data,ensure_ascii=False,indent=2),encoding='utf-8')
(ROOT/'robots.txt').write_text('User-agent: *\nAllow: /\n'+(f'Sitemap: {SITE_URL}/sitemap.xml\n' if SITE_URL else ''),encoding='utf-8')
if SITE_URL:
    urls=[SITE_URL+'/',SITE_URL+'/en/',SITE_URL+'/ar/',SITE_URL+'/videos/',SITE_URL+'/en/videos/',SITE_URL+'/ar/videos/']+[SITE_URL+f'/livres/{b["slug"]}/' for b in books]
    (ROOT/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join(f'<url><loc>{h(x)}</loc></url>' for x in urls)+'</urlset>',encoding='utf-8')
else:
    (ROOT/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!-- Relancer python build.py --site-url https://votre-domaine pour générer le sitemap. -->\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>',encoding='utf-8')
print(f"Site généré : {len(books)} ouvrages, {len(videos)} vidéos, {len(books)+6} pages HTML (FR, EN, AR).")
if not SITE_URL:print('Avant mise en ligne : ajouter --site-url https://domaine-publie pour les balises de partage absolues.')
