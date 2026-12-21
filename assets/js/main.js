(()=>{
  const filters=[...document.querySelectorAll('[data-filter]')],cards=[...document.querySelectorAll('[data-book]')],groups=[...document.querySelectorAll('[data-category-group]')],search=document.querySelector('#book-search'),empty=document.querySelector('#empty-results'),count=document.querySelector('#results-count');
  const pageLang=(document.documentElement.lang||'fr').toLowerCase().slice(0,2);
  let active='tout';
  const normalize=v=>(v||'').toLocaleLowerCase(pageLang==='ar'?'ar':'fr').normalize('NFD').replace(/[\u0300-\u036f\u064B-\u065F\u0670]/g,'').replace(/[أإآ]/g,'ا');
  const fmtCatCount=n=>pageLang==='ar'?`${n} ${n>1?'كتب':'كتاب'}`:(pageLang==='en'?`${n} book${n>1?'s':''}`:`${n} ouvrage${n>1?'s':''}`);
  const fmtResultsCount=n=>pageLang==='ar'?`${n} ${n>1?'كتب معروضة':'كتاب معروض'}`:(pageLang==='en'?`${n} book${n>1?'s':''} shown`:`${n} ouvrage${n>1?'s':''} affiché${n>1?'s':''}`);
  const render=()=>{
    const term=normalize(search?.value.trim());let visible=0;
    for(const card of cards){const matchesCategory=active==='tout'||card.dataset.category===active;const matchesText=normalize(card.dataset.search).includes(term);const show=matchesCategory&&matchesText;card.hidden=!show;card.style.display=show?'':'none';if(show)visible++;}
    for(const group of groups){const groupVisible=[...group.querySelectorAll('[data-book]')].filter(c=>!c.hidden).length;group.hidden=groupVisible===0;group.style.display=groupVisible===0?'none':'';const badge=group.querySelector('[data-category-count]');if(badge)badge.textContent=fmtCatCount(groupVisible);}
    if(empty)empty.classList.toggle('show',visible===0);
    if(count)count.textContent=fmtResultsCount(visible);
  };
  filters.forEach(button=>button.addEventListener('click',()=>{active=button.dataset.filter;filters.forEach(b=>b.setAttribute('aria-pressed',String(b===button)));render()}));
  search?.addEventListener('input',render);render();
  const toast=document.querySelector('#toast');let hideTimer;
  const notify=t=>{if(!toast)return;toast.textContent=t;toast.classList.add('visible');clearTimeout(hideTimer);hideTimer=setTimeout(()=>toast.classList.remove('visible'),2600)};
  document.querySelectorAll('[data-share]').forEach(btn=>btn.addEventListener('click',async()=>{
    const title=btn.dataset.title||document.title;
    const msgCopied=pageLang==='ar'?'تم نسخ الرابط إلى الحافظة':(pageLang==='en'?'Link copied to clipboard':'Lien copié dans le presse-papiers');
    const msgManual=pageLang==='ar'?'انسخ عنوان الصفحة لمشاركته':(pageLang==='en'?'Copy this page URL to share it':'Copiez l’adresse de cette page pour la partager');
    const msgErr=pageLang==='ar'?'المشاركة غير متاحة على هذا الجهاز':(pageLang==='en'?'Sharing unavailable on this device':'Partage indisponible sur cet appareil');
    try{if(navigator.share){await navigator.share({title,url:location.href});return;}if(navigator.clipboard){await navigator.clipboard.writeText(location.href);notify(msgCopied);return;}notify(msgManual);}
    catch(e){if(e.name!=='AbortError')notify(msgErr);}
  }));
  const API='https://abacus.jasoncameron.dev';
  const safeKey=s=>String(s||'').toLowerCase().replace(/[^a-z0-9_-]/g,'-').slice(0,55);
  const fmt=n=>Number(n||0).toLocaleString(document.documentElement.lang==='ar'?'ar-EG':'fr-FR');
  const readCount=async(ns,key)=>{try{const r=await fetch(`${API}/get/${ns}/${key}`);if(!r.ok)return 0;const d=await r.json();return Number(d.value||0);}catch{return null;}};
  const hitCount=async(ns,key)=>{try{const r=await fetch(`${API}/hit/${ns}/${key}`,{keepalive:true});if(!r.ok)return null;const d=await r.json();return Number(d.value||0);}catch{return null;}};
  const visitEl=document.querySelector('[data-visit-counter]');
  if(visitEl){
    const ns=visitEl.dataset.visitCounter,key=safeKey(visitEl.dataset.visitKey||'visits'),out=visitEl.querySelector('[data-visit-count]');
    const flag=`visited_${ns}_${key}`;
    const done=sessionStorage.getItem(flag);
    (done?readCount(ns,key):hitCount(ns,key)).then(v=>{if(v!==null&&out){out.textContent=fmt(v);if(!done)sessionStorage.setItem(flag,'1');}});
  }
  const dlEl=document.querySelector('[data-dl-counter]');
  if(dlEl){
    const ns=dlEl.dataset.dlNs||'institut-excellence-v1',slug=dlEl.dataset.dlCounter,key=safeKey('dl-'+slug),out=dlEl.querySelector('[data-dl-count]');
    readCount(ns,key).then(v=>{if(v!==null&&out)out.textContent=fmt(v);});
    document.querySelectorAll('[data-dl-trigger]').forEach(el=>el.addEventListener('click',()=>{
      hitCount(ns,key).then(v=>{if(v!==null&&out)out.textContent=fmt(v);});
    }));
  }
  const promoStage=document.querySelector('[data-promo-stage]');
  if(promoStage){
    const facade=promoStage.querySelector('[data-promo-trigger]'),video=promoStage.querySelector('[data-promo-video]'),vStat=document.querySelector('[data-video-counter]'),vOut=vStat?.querySelector('[data-video-count]');
    const vNs=vStat?.dataset.videoNs||'institut-excellence-v1',vKey=safeKey('vid-'+(vStat?.dataset.videoCounter||'promo'));
    let countedPlay=false;
    if(vOut)readCount(vNs,vKey).then(v=>{if(v!==null)vOut.textContent=fmt(v);});
    const launchVideo=(scrollInto)=>{
      if(scrollInto)document.querySelector('#presentation')?.scrollIntoView({behavior:'smooth',block:'center'});
      const mobile=window.matchMedia('(max-width: 680px)').matches;
      const targetSrc=mobile?promoStage.dataset.srcMobile:promoStage.dataset.srcDesktop;
      const targetPoster=mobile?promoStage.dataset.posterMobile:promoStage.dataset.posterDesktop;
      if(!video.getAttribute('src')||video.getAttribute('src')!==targetSrc){
        video.setAttribute('poster',targetPoster||'');
        video.setAttribute('src',targetSrc||'');
        video.load();
      }
      if(facade)facade.hidden=true;
      video.hidden=false;
      video.play().catch(()=>{});
      if(!countedPlay){
        countedPlay=true;
        hitCount(vNs,vKey).then(v=>{if(v!==null&&vOut)vOut.textContent=fmt(v);});
      }
    };
    facade?.addEventListener('click',()=>launchVideo(false));
    document.querySelectorAll('[data-play-promo]').forEach(btn=>btn.addEventListener('click',e=>{
      e.preventDefault();
      launchVideo(btn.tagName==='A');
    }));
  }
  const ytStage=document.querySelector('[data-yt-stage]');
  if(ytStage){
    const loadYt=(scroll)=>{
      if(scroll)document.querySelector('#apercu-video')?.scrollIntoView({behavior:'smooth',block:'center'});
      if(ytStage.querySelector('iframe'))return;
      const id=ytStage.dataset.ytId,title=ytStage.dataset.ytTitle||'Présentation vidéo';
      if(!id)return;
      const ifr=document.createElement('iframe');
      ifr.src=`https://www.youtube-nocookie.com/embed/${encodeURIComponent(id)}?autoplay=1&rel=0`;
      ifr.title=title;
      ifr.allow='accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share';
      ifr.referrerPolicy='strict-origin-when-cross-origin';
      ifr.allowFullscreen=true;
      ytStage.innerHTML='';
      ytStage.appendChild(ifr);
    };
    ytStage.querySelector('[data-yt-trigger]')?.addEventListener('click',()=>loadYt(false));
    document.querySelectorAll('[data-yt-jump]').forEach(btn=>btn.addEventListener('click',e=>{
      e.preventDefault();
      loadYt(btn.tagName==='A');
    }));
  }
  const bookVidStage=document.querySelector('[data-book-video-stage]');
  if(bookVidStage){
    const facade=bookVidStage.querySelector('[data-book-video-trigger]'),video=bookVidStage.querySelector('[data-book-video-el]');
    const launchBookVid=scroll=>{
      if(scroll)document.querySelector('#apercu-video')?.scrollIntoView({behavior:'smooth',block:'center'});
      const targetSrc=bookVidStage.dataset.src||'',targetPoster=bookVidStage.dataset.poster||'';
      if(video&&targetSrc&&video.getAttribute('src')!==targetSrc){
        if(targetPoster)video.setAttribute('poster',targetPoster);
        video.setAttribute('src',targetSrc);
        video.load();
      }
      if(facade)facade.hidden=true;
      if(video){video.hidden=false;video.play().catch(()=>{});}
    };
    facade?.addEventListener('click',()=>launchBookVid(false));
    document.querySelectorAll('[data-book-video-jump]').forEach(btn=>btn.addEventListener('click',e=>{
      e.preventDefault();
      launchBookVid(btn.tagName==='A');
    }));
  }
  const audioBox=document.querySelector('[data-audio-player]');
  if(audioBox){
    const el=audioBox.querySelector('[data-audio-el]');
    const toggleBtn=audioBox.querySelector('[data-audio-toggle]');
    const icoPlay=toggleBtn?.querySelector('.ico-play');
    const icoPause=toggleBtn?.querySelector('.ico-pause');
    const seek=audioBox.querySelector('[data-audio-seek]');
    const curOut=audioBox.querySelector('[data-audio-current]');
    const totOut=audioBox.querySelector('[data-audio-total]');
    const speedBtn=audioBox.querySelector('[data-audio-speed]');
    const statusOut=audioBox.querySelector('[data-audio-status]');
    const resumePill=audioBox.querySelector('[data-audio-resume]');
    const resumeTxt=audioBox.querySelector('[data-audio-resume-text]');
    const resetBtn=audioBox.querySelector('[data-audio-reset]');
    const aStat=audioBox.querySelector('[data-audio-counter]');
    const aOut=aStat?.querySelector('[data-audio-count]');
    const aNs=aStat?.dataset.audioNs||'institut-excellence-v1';
    const slug=audioBox.dataset.audioSlug||'';
    const src=audioBox.dataset.audioSrc||'';
    const lang=audioBox.dataset.audioLang||document.documentElement.lang||'fr';
    const isAr=lang==='ar';
    const aKey=safeKey('aud-'+slug);
    const posKey='ie_audio_pos_'+slug;
    const rateKey='ie_audio_rate';
    const rates=[1,1.25,1.5,2,0.75];
    let loaded=false,counted=false,seeking=false,lastSave=0;
    let savedPos=Number(localStorage.getItem(posKey)||0);
    if(!Number.isFinite(savedPos)||savedPos<10)savedPos=0;
    let rate=Number(localStorage.getItem(rateKey)||1);
    if(!rates.includes(rate))rate=1;
    const fmtClock=sec=>{
      const s=Math.max(0,Math.floor(sec||0));
      const h=Math.floor(s/3600),m=Math.floor((s%3600)/60),r=s%60;
      const p=n=>String(n).padStart(2,'0');
      return h?`${h}:${p(m)}:${p(r)}`:`${p(m)}:${p(r)}`;
    };
    const setStatus=t=>{if(statusOut)statusOut.textContent=t;};
    const syncRate=()=>{
      if(el)el.playbackRate=rate;
      if(speedBtn)speedBtn.textContent=`${rate}×`;
    };
    syncRate();
    if(aOut&&slug)readCount(aNs,aKey).then(v=>{if(v!==null)aOut.textContent=fmt(v);});
    if(savedPos>=10&&resumePill&&resumeTxt){
      resumeTxt.textContent=isAr?`متابعة من ${fmtClock(savedPos)}`:`Reprise à ${fmtClock(savedPos)}`;
      resumePill.hidden=false;
      if(curOut)curOut.textContent=fmtClock(savedPos);
    }
    const updatePlayUi=playing=>{
      if(!toggleBtn)return;
      toggleBtn.setAttribute('aria-pressed',String(playing));
      toggleBtn.setAttribute('aria-label',playing?(isAr?'إيقاف مؤقت':'Mettre en pause'):(isAr?'تشغيل الكتاب الصوتي':'Lancer la lecture audio'));
      if(icoPlay)icoPlay.hidden=playing;
      if(icoPause)icoPause.hidden=!playing;
    };
    const setupMediaSession=()=>{
      if(!('mediaSession' in navigator))return;
      try{
        navigator.mediaSession.metadata=new MediaMetadata({
          title:audioBox.dataset.audioTitle||document.title,
          artist:audioBox.dataset.audioAuthor||'Institut de l’Excellence',
          album:isAr?'معهد الإحسان لتعليم القرآن':'Institut de l’Excellence',
          artwork:audioBox.dataset.audioCover?[{src:new URL(audioBox.dataset.audioCover,location.href).href}]:[]
        });
        navigator.mediaSession.setActionHandler('play',()=>startPlay());
        navigator.mediaSession.setActionHandler('pause',()=>el.pause());
        navigator.mediaSession.setActionHandler('seekbackward',()=>{if(el.duration)el.currentTime=Math.max(0,el.currentTime-15);});
        navigator.mediaSession.setActionHandler('seekforward',()=>{if(el.duration)el.currentTime=Math.min(el.duration,el.currentTime+15);});
        navigator.mediaSession.setActionHandler('seekto',d=>{if(d.seekTime!=null&&el.duration)el.currentTime=d.seekTime;});
      }catch{}
    };
    const ensureLoaded=()=>{
      if(loaded||!el||!src)return;
      loaded=true;
      el.src=src;
      el.playbackRate=rate;
      setStatus(isAr?'جاري تحميل الصوت…':'Chargement de l’audio…');
      el.load();
    };
    const startPlay=()=>{
      if(!el||!src)return;
      ensureLoaded();
      el.play().then(()=>{
        setupMediaSession();
        if(!counted&&slug){
          counted=true;
          hitCount(aNs,aKey).then(v=>{if(v!==null&&aOut)aOut.textContent=fmt(v);});
        }
      }).catch(()=>{
        updatePlayUi(false);
        setStatus(isAr?'تعذّر تشغيل الملف الصوتي حاليًا.':'Lecture audio indisponible pour le moment.');
      });
    };
    toggleBtn?.addEventListener('click',()=>{
      if(!el)return;
      if(el.paused)startPlay();else el.pause();
    });
    audioBox.querySelectorAll('[data-audio-skip]').forEach(btn=>btn.addEventListener('click',()=>{
      if(!el)return;
      ensureLoaded();
      const delta=Number(btn.dataset.audioSkip||0);
      const dur=Number.isFinite(el.duration)?el.duration:Number(audioBox.dataset.audioDuration||0);
      const next=Math.max(0,dur?Math.min(dur,(el.currentTime||savedPos)+delta):(el.currentTime||savedPos)+delta);
      el.currentTime=next;
      if(curOut)curOut.textContent=fmtClock(next);
    }));
    speedBtn?.addEventListener('click',()=>{
      const nextIdx=(rates.indexOf(rate)+1)%rates.length;
      rate=rates[nextIdx];
      localStorage.setItem(rateKey,String(rate));
      syncRate();
    });
    seek?.addEventListener('input',()=>{
      seeking=true;
      const dur=Number.isFinite(el?.duration)&&el.duration>0?el.duration:Number(audioBox.dataset.audioDuration||0);
      if(dur&&curOut)curOut.textContent=fmtClock((Number(seek.value)/1000)*dur);
    });
    seek?.addEventListener('change',()=>{
      seeking=false;
      if(!el)return;
      ensureLoaded();
      const dur=Number.isFinite(el.duration)&&el.duration>0?el.duration:Number(audioBox.dataset.audioDuration||0);
      if(dur)el.currentTime=(Number(seek.value)/1000)*dur;
    });
    resetBtn?.addEventListener('click',()=>{
      savedPos=0;
      localStorage.removeItem(posKey);
      if(resumePill)resumePill.hidden=true;
      if(el&&loaded)el.currentTime=0;
      if(curOut)curOut.textContent='00:00';
      if(seek)seek.value='0';
    });
    el?.addEventListener('loadedmetadata',()=>{
      if(totOut&&Number.isFinite(el.duration))totOut.textContent=fmtClock(el.duration);
      el.playbackRate=rate;
      if(savedPos>=10&&Number.isFinite(el.duration)&&savedPos<el.duration-15){
        el.currentTime=savedPos;
      }
    });
    el?.addEventListener('play',()=>{
      updatePlayUi(true);
      setStatus(isAr?'قيد التشغيل…':'Lecture en cours…');
    });
    el?.addEventListener('pause',()=>{
      updatePlayUi(false);
      if(el.currentTime>0&&!el.ended){
        localStorage.setItem(posKey,String(Math.floor(el.currentTime)));
        setStatus(isAr?`متوقف مؤقتًا عند ${fmtClock(el.currentTime)}`:`En pause à ${fmtClock(el.currentTime)}`);
      }
    });
    el?.addEventListener('timeupdate',()=>{
      if(!Number.isFinite(el.duration)||el.duration<=0)return;
      if(!seeking){
        if(curOut)curOut.textContent=fmtClock(el.currentTime);
        if(seek)seek.value=String(Math.round((el.currentTime/el.duration)*1000));
      }
      const now=Date.now();
      if(now-lastSave>3000&&el.currentTime>=10){
        lastSave=now;
        localStorage.setItem(posKey,String(Math.floor(el.currentTime)));
      }
    });
    el?.addEventListener('ended',()=>{
      updatePlayUi(false);
      localStorage.removeItem(posKey);
      if(resumePill)resumePill.hidden=true;
      setStatus(isAr?'اكتملت قراءة الكتاب.':'Lecture terminée.');
    });
    el?.addEventListener('error',()=>{
      updatePlayUi(false);
      const msg=isAr?'تعذّر تحميل الملف الصوتي. حاول مجددًا لاحقًا.':'Impossible de charger le fichier audio. Réessayez plus tard.';
      setStatus(msg);
      notify(msg);
    });
    document.querySelectorAll('[data-audio-jump]').forEach(btn=>btn.addEventListener('click',e=>{
      e.preventDefault();
      audioBox.scrollIntoView({behavior:'smooth',block:'center'});
      startPlay();
    }));
  }
})();
