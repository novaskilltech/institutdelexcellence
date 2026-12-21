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
books=json.loads((ROOT/'livres.json').read_text(encoding='utf-8'))
h=lambda value:html.escape(str(value),quote=True)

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
    ARABIC_BOLD_FONTS=['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf','C:/Windows/Fonts/tahomabd.ttf','C:/Windows/Fonts/arialbd.ttf','C:/Windows/Fonts/segoeuib.ttf']
    ARABIC_FONTS=['/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf','C:/Windows/Fonts/tahoma.ttf','C:/Windows/Fonts/arial.ttf','C:/Windows/Fonts/segoeui.ttf']
    def is_arabic_book(b):
        return b is not None and (b.get('langue')=='العربية' or any('\u0600'<=c<='\u06ff' for c in str(b.get('titre',''))))
    def F(paths,size):
        for p in paths:
            if Path(p).is_file():
                try:return ImageFont.truetype(p,size)
                except OSError:continue
        return ImageFont.load_default()
    def og_image(book=None):
        W,H=1200,630;im=Image.new('RGB',(W,H),(19,56,47));d=ImageDraw.Draw(im)
        ar=is_arabic_book(book)
        # Art direction: luminous green circles and small brass ornaments
        d.ellipse((650,-340,1390,390),fill=(25,68,56))
        d.ellipse((790,330,1230,770),outline=(128,115,78),width=2)
        if ar:
            d.line((645,104,760,104),fill=(184,144,83),width=3)
            d.text((760,57),'معهد الإحسان لتعليم القرآن',font=F(ARABIC_BOLD_FONTS,25),fill=(230,209,164),anchor='ra',direction='rtl',language='ar')
        else:
            d.line((65,104,180,104),fill=(184,144,83),width=3)
            d.text((65,57),'INSTITUT DE L’EXCELLENCE',font=F(SANS_FONTS,25),fill=(230,209,164))
        title=book['titre'] if book else 'Des savoirs à transmettre.\nDes livres à partager.'
        max_chars=28 if ar else (26 if book else 29)
        # Split by character length without cutting words.
        lines=[]
        for segment in title.split('\n'):
            lines+=textwrap.wrap(segment,width=max_chars,break_long_words=False,break_on_hyphens=False)
        top=161
        for line in lines[:4]:
            if ar:
                d.text((760,top),line,font=F(ARABIC_BOLD_FONTS,46),fill=(249,248,239),anchor='ra',direction='rtl',language='ar')
                top+=74
            else:
                d.text((65,top),line,font=F(SERIF_FONTS,51 if book else 52),fill=(249,248,239))
                top+=80
        subtitle=(book['accroche'] if book else 'Maison d’édition · Spiritualité, Coran, fiqh, histoire & éducation')
        sublines=textwrap.wrap(subtitle,width=52)
        y=max(420,top+8)
        for line in sublines[:2]:
            if ar:
                d.text((760,y),line,font=F(ARABIC_FONTS,22),fill=(205,215,202),anchor='ra',direction='rtl',language='ar')
            else:
                d.text((66,y),line,font=F(SANS_FONTS,21),fill=(205,215,202))
            y+=34
        pill_font=F(ARABIC_BOLD_FONTS if ar else SANS_FONTS,18)
        if ar:
            pill_txt=(book.get('prix') or 'إصدار مدفوع') if (book.get('categorie_id')=='payants' or book.get('payant') or book.get('prix')) else 'مجاني · متاح للجميع'
            tb=d.textbbox((0,0),pill_txt,font=pill_font)
            pw=(tb[2]-tb[0])+48
            d.rounded_rectangle((760-pw,550,760,591),radius=18,fill=(239,230,210))
            d.text((736,558),pill_txt,font=pill_font,fill=(23,61,51),anchor='ra',direction='rtl',language='ar')
        else:
            pill_txt=(book.get('prix') or 'ÉDITION PAYANTE').upper() if (book and (book.get('categorie_id')=='payants' or book.get('payant') or book.get('prix'))) else ('MAISON D’ÉDITION · ACCÈS LIBRE' if not book else 'ACCÈS GRATUIT')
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
            showcase=[books[i] for i in (0,len(books)//2,len(books)-1) if i<len(books)]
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
    home_og=og_image()
    home_og.save(ROOT/'assets/img/partage/institut-excellence.jpg',quality=89,optimize=True)
    home_og.save(ROOT/'assets/img/partage/institut-excellence.png',optimize=True)
except ImportError:
    print('Pillow absent : prévisualisations OpenGraph non régénérées')

ICON='''<svg width="29" height="29" viewBox="0 0 64 64" aria-hidden="true"><g fill="none" stroke="currentColor" stroke-width="3.7" stroke-linecap="round" stroke-linejoin="round"><path d="M32 18c-7-6-13-7-21-6v33c9-1 15 1 21 6 6-5 12-7 21-6V12c-8-1-14 0-21 6Z"/><path d="M32 18v33M16 22c5 0 8 1 11 4m10 0c3-3 6-4 11-4"/></g></svg>'''

def absolute(path):
    return SITE_URL+'/'+path.lstrip('/') if SITE_URL else path

def meta(title,description,url,og,lang='fr'):
    canonical=f'<link rel="canonical" href="{h(absolute(url))}">' if SITE_URL else ''
    ogurl=f'<meta property="og:url" content="{h(absolute(url))}">' if SITE_URL else ''
    img=absolute(og)
    secure=f'<meta property="og:image:secure_url" content="{h(img)}">' if img.startswith('https://') else ''
    locale='ar_AR' if lang=='ar' else 'fr_FR'
    site_name='معهد الإحسان لتعليم القرآن' if lang=='ar' else 'Institut de l’Excellence'
    return f'''<meta name="description" content="{h(description)}">
<meta property="og:type" content="{'book' if url!='/' else 'website'}">
<meta property="og:locale" content="{locale}">
<meta property="og:site_name" content="{h(site_name)}">
<meta property="og:title" content="{h(title)}">
<meta property="og:description" content="{h(description)}">
<meta property="og:image" content="{h(img)}">
{secure}<meta property="og:image:type" content="image/jpeg"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630"><meta property="og:image:alt" content="{h(title)}">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{h(title)}"><meta name="twitter:description" content="{h(description)}"><meta name="twitter:image" content="{h(img)}"><meta name="twitter:image:alt" content="{h(title)}">
{canonical}{ogurl}'''

def header(prefix,lang='fr'):
    if lang=='ar':
        return f'''<a class="skip" href="#main">الانتقال إلى المحتوى</a>
<header class="site-header"><div class="container nav"><a class="brand" href="{prefix}index.html" aria-label="الرئيسية — معهد الإحسان لتعليم القرآن"><span class="brand-mark">{ICON}</span><span><span class="brand-name">معهد الإحسان لتعليم القرآن</span><span class="brand-sub">دار نشر</span></span></a>
<nav class="nav-links" aria-label="التنقل الرئيسي"><a class="nav-video" href="{prefix}index.html#presentation">الفيديو</a><a href="{prefix}index.html#catalogue">الإصدارات</a><a class="nav-about" href="{prefix}index.html#mission">رسالتنا</a><a class="nav-cta" href="{prefix}index.html#catalogue">اقرأ مجانًا</a></nav></div></header>'''
    return f'''<a class="skip" href="#main">Aller au contenu</a>
<header class="site-header"><div class="container nav"><a class="brand" href="{prefix}index.html" aria-label="Accueil — Institut de l’Excellence"><span class="brand-mark">{ICON}</span><span><span class="brand-name">Institut de l’Excellence</span><span class="brand-sub">Maison d’édition</span></span></a>
<nav class="nav-links" aria-label="Navigation principale"><a class="nav-video" href="{prefix}index.html#presentation">La vidéo</a><a href="{prefix}index.html#catalogue">Les ouvrages</a><a class="nav-about" href="{prefix}index.html#mission">Notre mission</a><a class="nav-cta" href="{prefix}index.html#catalogue">Lire gratuitement</a></nav></div></header>'''

def footer(prefix,lang='fr'):
    if lang=='ar':
        return f'''<footer class="footer"><div class="container"><div class="footer-top"><div><a class="brand" href="{prefix}index.html"><span class="brand-mark">{ICON}</span><span><span class="brand-name">معهد الإحسان لتعليم القرآن</span><span class="brand-sub">دار نشر</span></span></a><p class="footer-text">مؤلفات في النقل والتفكر، متاحة للقراءة والتحميل مجانًا.</p></div><nav class="footer-nav" aria-label="روابط التذييل"><a href="{prefix}index.html#catalogue">الفهرس</a><a href="{prefix}index.html#mission">رسالتنا</a><a href="{prefix}index.html#accueil">الرئيسية</a></nav></div><div class="footer-bottom"><span>© 2026 معهد الإحسان لتعليم القرآن · جميع الحقوق محفوظة على المؤلفات.</span><span class="site-visits" data-visit-counter="institut-excellence-v1" data-visit-key="site-visits">زيارات الموقع : <strong data-visit-count>—</strong></span></div></div></footer><div class="toast" id="toast" role="status" aria-live="polite"></div>'''
    return f'''<footer class="footer"><div class="container"><div class="footer-top"><div><a class="brand" href="{prefix}index.html"><span class="brand-mark">{ICON}</span><span><span class="brand-name">Institut de l’Excellence</span><span class="brand-sub">Maison d’édition</span></span></a><p class="footer-text">Des ouvrages de transmission et de réflexion, proposés en lecture et en téléchargement gratuits.</p></div><nav class="footer-nav" aria-label="Liens de pied de page"><a href="{prefix}index.html#catalogue">Catalogue</a><a href="{prefix}index.html#mission">Notre mission</a><a href="{prefix}index.html#accueil">Accueil</a></nav></div><div class="footer-bottom"><span>© 2026 Institut de l’Excellence · Tous droits réservés sur les ouvrages.</span><span class="site-visits" data-visit-counter="institut-excellence-v1" data-visit-key="site-visits">Visites du site : <strong data-visit-count>—</strong></span></div></div></footer><div class="toast" id="toast" role="status" aria-live="polite"></div>'''

def shell(title,description,url,og,content,prefix='',lang='fr'):
    html_attr='lang="ar" dir="rtl"' if lang=='ar' else 'lang="fr"'
    return f'''<!DOCTYPE html><html {html_attr}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#163b33"><title>{h(title)}</title>
{meta(title,description,url,og,lang)}
<link rel="icon" href="{prefix}assets/img/favicon.svg" type="image/svg+xml"><link rel="manifest" href="{prefix}manifest.webmanifest"><link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin><link rel="stylesheet" href="{prefix}assets/css/style.css"></head><body>{header(prefix,lang)}{content}{footer(prefix,lang)}<script defer src="{prefix}assets/js/main.js"></script></body></html>'''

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

def extract_yt_info(url):
    u=str(url or '').strip()
    if not u:return '',''
    m=re.search(r'(?:youtube\.com/(?:shorts/|watch\?v=|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})',u)
    yt_id=m.group(1) if m else ''
    is_short='/shorts/' in u.lower()
    return yt_id,('short' if is_short else 'wide')

def card(b):
    ar=is_arabic_book(b)
    has_vid=bool(b.get('lien_youtube'))
    has_audio=bool(safe_audio_meta(b))
    if ar:
        badge=b.get('prix') or 'مدفوع' if is_paid(b) else 'مجاني'
        dir_attr=' dir="rtl" lang="ar"'
        aria_lbl=f"استعراض {b['titre']}"
        alt_txt=f"غلاف كتاب {b['titre']}"
        pages_txt=f"{b['pages']} صفحة · PDF"+(' · 🎧 صوتي' if has_audio else '')+(' · ▶ فيديو' if has_vid else '')
        more_txt='استعراض <span class="arrow" aria-hidden="true">←</span>'
    else:
        badge=b.get('prix') or 'Payant' if is_paid(b) else 'Gratuit'
        dir_attr=''
        aria_lbl=f"Découvrir {b['titre']}"
        alt_txt=f"Couverture du livre {b['titre']}"
        pages_txt=f"{b['pages']} pages · PDF"+(' · 🎧 Audio' if has_audio else '')+(' · ▶ Vidéo' if has_vid else '')
        more_txt='Découvrir <span class="arrow" aria-hidden="true">→</span>'
    audio_kw=' audio livre audio ecoute صوتي استماع' if has_audio else ''
    return f'''<article class="book-card" data-book data-category="{h(b['categorie_id'])}" data-search="{h(' '.join([b['titre'],b['accroche'],b['description'],b['collection'],b['categorie'],b.get('auteur','')])+audio_kw)}"><a href="livres/{h(b['slug'])}/" class="book-media" aria-label="{h(aria_lbl)}"><img class="book-cover" src="{h(b['cover'])}" alt="{h(alt_txt)}" loading="lazy"><span class="free-pill">{h(badge)}</span></a><div class="book-body"{dir_attr}><span class="book-collection">{h(b['collection'])}</span><h3 class="book-title"><a href="livres/{h(b['slug'])}/">{h(b['titre'])}</a></h3><p class="book-excerpt">{h(format_excerpt(b['accroche']))}</p><div class="book-bottom"><span>{pages_txt}</span><a class="link-arrow" href="livres/{h(b['slug'])}/">{more_txt}</a></div></div></article>'''

categories=[('tout','Tous les livres'),('histoires','Histoire & biographies'),('priere','Prière & spiritualité'),('education','Éducation'),('coran','Sciences du Coran'),('fiqh','Jurisprudence'),('payants','Livres payants')]
filters=''.join(f'<button type="button" class="filter-btn" data-filter="{h(key)}" aria-pressed="{str(i==0).lower()}">{h(label)}</button>' for i,(key,label) in enumerate(categories))
grouped_books=[]
seen_cats={k for k,_ in categories[1:]}
for key,label in categories[1:]:
    cat_books=[b for b in books if b.get('categorie_id')==key]
    if cat_books:
        grouped_books.append((key,label,cat_books))
other_cat_books=[b for b in books if b.get('categorie_id') not in seen_cats]
if other_cat_books:
    grouped_books.append(('autres','Autres ouvrages',other_cat_books))
books_html=''.join(
    f'<section class="category-group" data-category-group="{h(key)}">'
    f'<div class="category-header"><h3 class="category-title serif">{h(label)}</h3>'
    f'<span class="category-count" data-category-count>{len(cat_books)} ouvrage{"s" if len(cat_books)>1 else ""}</span></div>'
    f'<div class="book-grid">{"".join(card(b) for b in cat_books)}</div></section>'
    for key,label,cat_books in grouped_books
)
hero_books=[books[i] for i in (2,1,3) if i<len(books)] or books[:3]
hero_imgs=''.join(f'<img class="hero-book {cls}" src="{b["cover"]}" alt="" aria-hidden="true" loading="eager">' for cls,b in zip(['one','two','three'],hero_books))
latest_books=list(reversed(books[-7:])) if books else []
def release_card(b,hidden=False):
    is_ar=any('\u0600'<=c<='\u06ff' for c in b['titre'])
    dir_attr=' dir="rtl"' if is_ar else ''
    tab_attr=' tabindex="-1"' if hidden else ''
    alt_text=f' alt=""' if hidden else f' alt="Couverture de {h(b["titre"])}"'
    return (
        f'<a class="release-3d-card" href="livres/{h(b["slug"])}/"{tab_attr}>'
        f'<span class="release-3d-cover-wrap">'
        f'<img class="release-3d-cover" src="{h(b["cover"])}"{alt_text} loading="lazy">'
        f'<span class="release-3d-badge">Nouveau</span>'
        f'</span>'
        f'<span class="release-3d-title"{dir_attr}>{h(b["titre"])}</span>'
        f'</a>'
    )
releases_primary=''.join(release_card(b,False) for b in latest_books)
releases_clone=''.join(release_card(b,True) for b in latest_books)
releases_section=(
    f'<section class="new-releases" aria-label="Nouveautés de l’Institut">'
    f'<div class="container new-releases-head">'
    f'<span class="eyebrow">✦ Nouveautés · {len(latest_books)} dernières parutions</span>'
    f'<span class="new-releases-sub">Survolez pour mettre en pause · Cliquez pour découvrir</span>'
    f'</div>'
    f'<div class="marquee-3d"><div class="marquee-track">'
    f'<div class="marquee-group">{releases_primary}</div>'
    f'<div class="marquee-group" aria-hidden="true">{releases_clone}</div>'
    f'</div></div></section>'
) if latest_books else ''
home_wa_text=quote(f"Institut de l’Excellence — Maison d’édition : ouvrages de spiritualité, sciences du Coran, fiqh, histoire et éducation en accès libre {absolute('/')}" if SITE_URL else "Institut de l’Excellence — Maison d’édition")
video_wa_text=quote(f"« Iqra’ — Lis ! » Découvrez en 3 minutes les 55 ouvrages de l’Institut de l’Excellence (accès gratuit en PDF & éditions papier) : {absolute('/#presentation')}" if SITE_URL else "« Iqra’ — Lis ! » Présentation vidéo — Institut de l’Excellence")
home_content=f'''<main id="main"><section class="hero" id="accueil"><div class="container hero-grid"><div><span class="eyebrow">Maison d’édition · Accès libre</span><h1 class="serif">Le savoir se <em>transmet.</em><br>Il se partage.</h1><p class="hero-copy">Maison d’édition de l’Institut de l’Excellence : des livres de spiritualité, sciences du Coran, fiqh, histoire et éducation conçus pour comprendre, apprendre et progresser.</p><div class="hero-actions"><a class="btn btn-primary" href="#catalogue">Explorer les ouvrages <span aria-hidden="true">↗</span></a><a class="btn btn-video-hero" href="#presentation" data-play-promo><span class="play-dot" aria-hidden="true">▶</span> Voir la vidéo (3 min)</a><a class="btn btn-outline" href="#mission">Découvrir l’Institut</a></div><div class="hero-notes"><span><span class="mini-check" aria-hidden="true">✦</span> Lecture libre</span><span><span class="mini-check" aria-hidden="true">✦</span> PDF gratuits</span><span><span class="mini-check" aria-hidden="true">✦</span> Sans inscription</span></div></div><div class="hero-art" aria-label="Sélection de couvertures de nos livres">{hero_imgs}<div class="hero-seal"><span aria-hidden="true">✦</span> {len(books)} ouvrages à découvrir</div></div></div></section>
{releases_section}
<section class="section video-showcase" id="presentation"><div class="container video-grid"><div class="video-copy"><span class="eyebrow">Manifeste vidéo · 3 minutes</span><h2 class="serif">Pourquoi renouer avec <em>la lecture</em> aujourd’hui ?</h2><p class="video-lead">Le tout premier mot révélé fut « Iqra’ — Lis ! ». Face au tumulte des écrans et au délaissement du livre, découvrez en trois minutes l’esprit de notre maison d’édition et les 6 grandes thématiques de nos {len(books)} ouvrages.</p><ul class="video-points"><li><span aria-hidden="true">✦</span> Voix off française &amp; sous-titres intégrés (sans musique)</li><li><span aria-hidden="true">✦</span> Présentation animée des 6 collections du catalogue</li><li><span aria-hidden="true">✦</span> Format adapté automatiquement (16:9 PC · 9:16 mobile)</li></ul><div class="video-actions"><button type="button" class="btn btn-gold" data-play-promo><span aria-hidden="true">▶</span> Lancer la vidéo (03:00)</button><a class="btn btn-ghost-light" href="https://wa.me/?text={video_wa_text}" target="_blank" rel="noopener">Partager sur WhatsApp</a></div><p class="video-stats" data-video-counter="promo-appel-lecture" data-video-ns="institut-excellence-v1"><span aria-hidden="true">◈</span> Déjà <strong data-video-count>—</strong> visionnages · Chargement à la demande (0 cookie)</p></div><div class="video-stage" data-promo-stage data-src-desktop="assets/video/appel-lecture-16x9.mp4" data-src-mobile="assets/video/appel-lecture-9x16.mp4" data-poster-desktop="assets/video/poster-16x9.webp" data-poster-mobile="assets/video/poster-9x16.webp"><button type="button" class="video-facade" data-promo-trigger aria-label="Lancer la vidéo de présentation : Pourquoi renouer avec la lecture (3 minutes)"><picture><source media="(max-width: 680px)" srcset="assets/video/poster-9x16.webp"><img src="assets/video/poster-16x9.webp" alt="Aperçu de la vidéo : Lis, au nom de ton Seigneur — Présentation des ouvrages de l’Institut de l’Excellence" loading="lazy"></picture><span class="video-play-overlay"><span class="video-play-circle" aria-hidden="true">▶</span><span class="video-play-text"><strong>Écouter l’appel à la lecture</strong><span>03:00 · Voix off &amp; sous-titres · Sans musique</span></span></span></button><video class="video-player" data-promo-video controls playsinline preload="none" hidden></video><noscript><p class="video-noscript"><a href="assets/video/appel-lecture-16x9.mp4">Lire la vidéo de présentation (MP4, 3 min)</a></p></noscript></div></div></section>
<section class="section catalogue" id="catalogue"><div class="container"><div class="section-header"><div><span class="eyebrow">Notre bibliothèque</span><h2 class="serif">Les ouvrages de l’Institut</h2></div><p class="section-intro">Des textes de transmission, de pédagogie et de réflexion, à consulter ou à conserver gratuitement.</p></div><div class="toolbar"><div class="filters" role="group" aria-label="Filtrer les livres par catégorie">{filters}</div><label class="search" for="book-search"><span aria-hidden="true">⌕</span><span class="sr-only">Rechercher un ouvrage</span><input id="book-search" type="search" placeholder="Rechercher un livre…" autocomplete="off"></label></div><p class="results-count" id="results-count" role="status" aria-live="polite">{len(books)} ouvrages affichés</p><div class="category-groups" id="books">{books_html}</div><div class="empty-state" id="empty-results"><p>Aucun livre ne correspond à cette recherche.</p><p>Essayez un autre mot ou sélectionnez « Tous les livres ».</p></div></div></section>
<section class="section mission" id="mission"><div class="container"><div class="mission-grid"><div><span class="eyebrow">La vocation de l’Institut</span><blockquote>Éditer des livres qui rendent les savoirs <em>plus clairs, plus proches et plus utiles.</em></blockquote></div><div class="mission-copy"><p><strong>Notre ligne éditoriale :</strong> une lecture accessible sans renoncer à la rigueur, une présentation soignée et des références permettant d’aller plus loin.</p><p>Les publications sont offertes en lecture et au téléchargement. La gratuité ne supprime pas les droits d’auteur : chaque ouvrage conserve ses mentions et ses conditions d’utilisation.</p></div></div><div class="steps"><div class="step"><span class="step-symbol" aria-hidden="true">✧</span> Pédagogie accessible</div><div class="step"><span class="step-symbol" aria-hidden="true">◈</span> Sources & références</div><div class="step"><span class="step-symbol" aria-hidden="true">⌁</span> Transmission libre</div></div></div></section>
<section class="promise"><div class="container promise-grid"><div><span class="eyebrow">Une bibliothèque ouverte</span><h2>Un livre peut faire la différence.</h2><p>Choisissez un titre, lisez-le en ligne, téléchargez son PDF ou partagez l’Institut.</p></div><div class="hero-actions"><a class="btn" href="#catalogue">Consulter le catalogue <span aria-hidden="true">↗</span></a><a class="btn btn-outline" href="https://wa.me/?text={home_wa_text}" target="_blank" rel="noopener">Partager sur WhatsApp</a></div></div></section></main>'''
(ROOT/'index.html').write_text(shell('Institut de l’Excellence — Maison d’édition | Savoirs, spiritualité & histoire','Maison d’édition de l’Institut de l’Excellence : ouvrages de spiritualité, sciences du Coran, fiqh, histoire, biographies, éducation et calligraphie en lecture libre et éditions PDF.','/','assets/img/partage/institut-excellence.jpg',home_content),encoding='utf-8')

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
    yt_url=(b.get('lien_youtube') or '').strip()
    yt_id,yt_fmt=extract_yt_info(yt_url)
    mp4_url=(b.get('video_mp4') or '').strip()
    mp4_fmt=(b.get('video_format') or 'short').strip()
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
        details=f'''<main id="main"><section class="detail"><div class="container"><a class="back-link" href="../../index.html#catalogue"><span aria-hidden="true">→</span> العودة إلى الفهرس</a><div class="detail-grid"><div class="detail-image"><img src="{prefix}{h(b['cover'])}" alt="غلاف كتاب {h(b['titre'])}"></div><div class="detail-info"><span class="eyebrow">{h(b['collection'])}</span><h1 class="detail-title">{h(b['titre'])}</h1><p class="detail-lead">{h(b['accroche'])}</p><p class="detail-description">{h(b['description'])}</p><div class="detail-meta">{price_meta}{author_meta}<span>{b['pages']} صفحة</span><span>{h(b['date'])}</span><span>PDF</span>{dl_meta}</div><div class="detail-actions">{action_btns}<a class="btn btn-outline" href="https://wa.me/?text={wa_text}" target="_blank" rel="noopener">واتساب</a><button type="button" class="btn btn-outline" data-share data-title="{h(b['titre'])}">مشاركة</button></div><p class="detail-note">{note_txt}</p></div></div>{audio_section}{yt_section}</div></section><section class="other-books"><div class="container"><span class="eyebrow">تصفّح المزيد</span><h2>إصدارات أخرى للقراءة</h2><div class="other-grid">{other_html}</div></div></section></main>'''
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

(ROOT/'manifest.webmanifest').write_text(json.dumps({'name':'Institut de l’Excellence — Maison d’édition','short_name':'Institut Excellence','description':'Bibliothèque gratuite des ouvrages de l’Institut de l’Excellence','start_url':'/','display':'standalone','background_color':'#faf8f2','theme_color':'#163b33','icons':[{'src':'assets/img/favicon.svg','sizes':'any','type':'image/svg+xml'}]},ensure_ascii=False,indent=2),encoding='utf-8')
(ROOT/'robots.txt').write_text('User-agent: *\nAllow: /\n'+(f'Sitemap: {SITE_URL}/sitemap.xml\n' if SITE_URL else ''),encoding='utf-8')
if SITE_URL:
    urls=[SITE_URL+'/']+[SITE_URL+f'/livres/{b["slug"]}/' for b in books]
    (ROOT/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+''.join(f'<url><loc>{h(x)}</loc></url>' for x in urls)+'</urlset>',encoding='utf-8')
else:
    (ROOT/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<!-- Relancer python build.py --site-url https://votre-domaine pour générer le sitemap. -->\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"></urlset>',encoding='utf-8')
print(f"Site généré : {len(books)} ouvrages, {len(books)+1} pages HTML.")
if not SITE_URL:print('Avant mise en ligne : ajouter --site-url https://domaine-publie pour les balises de partage absolues.')
