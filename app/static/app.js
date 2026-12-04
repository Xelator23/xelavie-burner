/* Xelavie Burner: all writing decisions are revalidated by the server. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const root = document.documentElement;
  const themes = {
    classic:{description:'Dunkles Blaugrau · Türkis',colors:['#10171c','#182229','#1d2a32','#2d3b44','#ebf1f4','#99abb6','#44d2bf','#123f3d','#101b22','#0d1318','#082723']},
    black:{description:'Schwarz · Silber',colors:['#000','#0b0b0d','#141417','#303035','#eeeeef','#aaaab4','#d9dbe3','#242429','#050506','#000','#101014']},
    cinema:{description:'Bordeaux · Gold',colors:['#10090d','#201319','#2b171f','#51343e','#f6eee6','#c8b5b6','#e9c180','#402f23','#160d12','#130b10','#291b09']},
    signal:{description:'Studioblau · Cyan',colors:['#071017','#101e28','#152935','#2c4a5d','#e6f4fa','#a5bfcd','#6be3dc','#173b46','#08141e','#09131c','#062b30']},
    'oled-ruby':{description:'Reines Schwarz · Rubinrot',colors:['#000','#000','#060606','#29292d','#e1e1e6','#a2a2ad','#f17b90','#230b12','#000','#000','#26070e']},
    'oled-ice':{description:'Reines Schwarz · Eisblau',colors:['#000','#000','#060606','#29292d','#e1e1e6','#a2a2ad','#8dc4f4','#0a1827','#000','#000','#091d31']},
    'oled-emerald':{description:'Reines Schwarz · Smaragdgrün',colors:['#000','#000','#060606','#29292d','#e1e1e6','#a2a2ad','#71d9a4','#092017','#000','#000','#08271a']},
    'glass-light':{description:'Milchglas · Hellblau',colors:['#dce7f2','#edf3fa','#e3edf6','#a6b8cb','#172c43','#485f76','#1462a4','#d2e6f7','rgba(255,255,255,.55)','#e3edf6','#fff'],glass:['255 255 255','rgba(255,255,255,.9)','rgba(36,68,104,.12)','#f3f7fc','linear-gradient(115deg,rgba(255,255,255,.2),transparent 40%)','radial-gradient(ellipse at 25% 15%,rgba(113,192,255,.6),transparent 52%),radial-gradient(ellipse at 95% 53%,rgba(182,159,240,.4),transparent 57%),radial-gradient(ellipse at 33% 100%,rgba(139,217,213,.4),transparent 55%)']},
    'glass-dark':{description:'Graphitglas · Silber',colors:['#080809','#1b1b1d','#222224','#494744','#eeedeb','#b2b0ad','#e0dcd4','#302f2d','rgba(15,15,16,.36)','#161617','#181817'],glass:['22 22 23','rgba(243,238,227,.27)','rgba(0,0,0,.55)','#19191b','linear-gradient(115deg,rgba(239,233,220,.09),transparent 38%,rgba(239,233,220,.025) 70%,transparent)','linear-gradient(125deg,transparent 18%,rgba(205,197,184,.11) 32%,transparent 48%),radial-gradient(ellipse at 5% 25%,rgba(147,137,121,.27),transparent 58%),radial-gradient(ellipse at 95% 65%,rgba(166,168,172,.16),transparent 52%)']},
    'glass-ember':{description:'Rauchglas · Rot · Eisblau',colors:['#14151d','#272630','#302d39','#615563','#f1edf0','#c0bac4','#f2a0b2','#432b39','#171820','#1e1f29','#211018'],glass:['37 35 47','rgba(255,255,255,.23)','rgba(0,0,0,.32)','#24232e','linear-gradient(115deg,rgba(255,255,255,.1),rgba(255,255,255,.015))','radial-gradient(ellipse at 95% 10%,#602631,transparent 47%),radial-gradient(ellipse at 5% 90%,#154759,transparent 50%)']}
  };
  const design = {theme:'glass-dark',pattern:false,dimText:false,glassStrength:60};
  try {
    const saved = JSON.parse(localStorage.getItem('xelavie-burner-appearance') || '{}');
    if (Object.hasOwn(themes, saved.theme)) design.theme = saved.theme;
    if (typeof saved.pattern === 'boolean') design.pattern = saved.pattern;
    if (typeof saved.dimText === 'boolean') design.dimText = saved.dimText;
    if (Number.isFinite(saved.glassStrength)) design.glassStrength = Math.round(Math.max(0, Math.min(100, saved.glassStrength)));
  } catch { /* Storage may be disabled; the default theme remains usable. */ }
  function renderDesign() {
    const theme = themes[design.theme], oled = design.theme.startsWith('oled-');
    ['bg','panel','panel2','border','text','muted','accent','soft','input','sidebar','on-accent'].forEach((key,i) => root.style.setProperty('--'+key, theme.colors[i]));
    root.dataset.theme = design.theme;
    root.dataset.themePattern = String(design.pattern && ['cinema','signal'].includes(design.theme));
    root.style.colorScheme = design.theme === 'glass-light' ? 'light' : 'dark';
    root.style.setProperty('--danger', design.theme === 'glass-light' ? '#a33321' : '#f2a58f');
    if (oled && design.dimText) {root.style.setProperty('--text','#bec0c7');root.style.setProperty('--muted','#989ba6');}
    if (theme.glass) {
      ['rgb','edge','shadow','overlay','sheen','background'].forEach((key,i) => root.style.setProperty('--glass-'+key, theme.glass[i]));
      root.style.setProperty('--glass-strength', String(design.glassStrength / 100));
      root.style.setProperty('--glass-filter', design.glassStrength ? `blur(${design.glassStrength * .24}px)` : 'none');
      if (!design.glassStrength) root.style.setProperty('--glass-sheen','none');
    }
    $('theme').value = design.theme;
    $('theme-description').textContent = theme.description;
    $('pattern-option').hidden = !['cinema','signal'].includes(design.theme);
    $('pattern').checked = design.pattern;
    $('dim-option').hidden = !oled;
    $('dim').checked = design.dimText;
    $('glass-options').hidden = !theme.glass;
    $('glass-strength').value = design.glassStrength;
    $('glass-strength').setAttribute('aria-valuetext', `${design.glassStrength} Prozent`);
    $('glass-value').textContent = `${design.glassStrength} %`;
    try {localStorage.setItem('xelavie-burner-appearance', JSON.stringify(design));} catch { /* Nonessential. */ }
  }
  $('theme').addEventListener('change', () => {design.theme=$('theme').value;renderDesign();});
  $('pattern').addEventListener('change', () => {design.pattern=$('pattern').checked;renderDesign();});
  $('dim').addEventListener('change', () => {design.dimText=$('dim').checked;renderDesign();});
  $('glass-strength').addEventListener('input', () => {design.glassStrength=Number($('glass-strength').value);renderDesign();});
  renderDesign();

  const activeStatuses = new Set(['queued','running','waiting_media']);
  const statusLabels = {queued:'In Vorbereitung',running:'Läuft',waiting_media:'Wartet auf Rohling',completed:'Abgeschlossen',failed:'Fehlgeschlagen',interrupted:'Unterbrochen'};
  const modeLabels = {optical:'DVD / Blu-ray','windows-uefi':'Windows-Installation · UEFI / FAT32',data:'Dateien auf USB · exFAT'};
  const phaseLabels = {queued:'Vorbereiten',preparing:'Vorbereiten',prepare:'Vorbereiten',hashing:'Quelle prüfen',writing:'Schreiben',burning:'Brennen',burn:'Brennen',formatting:'USB vorbereiten',extracting:'ISO entpacken',copying:'Dateien kopieren',verifying:'Überprüfen',verify:'Überprüfen',waiting_media:'Nächster Rohling',completed:'Fertig',done:'Fertig',failed:'Fehlgeschlagen',interrupted:'Unterbrochen',ejecting:'Medium auswerfen'};
  const state = {csrf:'',sources:[],devices:[],jobs:[],inspected:null,busy:false,online:false,plan:null,selectedJob:null,inspectSequence:0,polling:false,view:'write',lastHistory:''};
  let timeZone = 'Europe/Berlin';
  const bytes = value => {
    const size = Number(value);
    if (!Number.isFinite(size) || size <= 0) return '—';
    if (size < 1000) return `${size} B`;
    const units=['kB','MB','GB','TB'],index=Math.min(3,Math.floor(Math.log10(size)/3)-1);
    return `${(size / (1000 ** (index+1))).toLocaleString('de-DE',{maximumFractionDigits:2})} ${units[index]}`;
  };
  const date = value => {
    if (!value) return '—';
    if (typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)) return value.split('-').reverse().join('.');
    const d = new Date(typeof value === 'number' && value < 1e12 ? value*1000 : value);
    return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleString('de-DE',{year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',timeZone,timeZoneName:'short'});
  };
  const objectName = value => typeof value === 'object' && value !== null ? String(value.name || value.id || '—') : String(value || '—');
  function element(tag, text, className) {const node=document.createElement(tag);if(text!==undefined)node.textContent=String(text);if(className)node.className=className;return node;}
  function notice(message) {$('notice').textContent=message || '';$('notice').hidden=!message;}
  function connected(online) {state.online=online;$('connection').textContent=online?'Mit Container verbunden':'Verbindung unterbrochen';$('connection').className='connection '+(online?'online':'offline');updateControls();}
  async function api(path, body) {
    const options={credentials:'same-origin',cache:'no-store',headers:{Accept:'application/json'}};
    if (body !== undefined) {options.method='POST';options.headers['Content-Type']='application/json';options.headers['X-CSRF-Token']=state.csrf;options.body=JSON.stringify(body);}
    let response;
    try {response=await fetch(path,options);} catch {connected(false);throw new Error('Keine Verbindung zum Container. Ein bereits gestarteter Auftrag kann dort weiterlaufen.');}
    let payload;
    try {payload=await response.json();} catch {throw new Error('Der Server hat keine gültige Antwort geliefert. Bitte die Verbindung prüfen.');}
    if (!response.ok) {
      if (response.status===401) throw new Error('Anmeldung erforderlich. Bitte die Seite neu laden und am Container anmelden.');
      throw new Error(payload.error || `Anfrage fehlgeschlagen (${response.status}).`);
    }
    connected(true);
    return payload;
  }
  function activeJob() {return state.jobs.find(j=>activeStatuses.has(j.status));}
  function currentSource() {return state.sources.find(s=>s.id===$('source').value);}
  function currentDevice() {return state.devices.find(d=>d.id===$('device').value);}
  function currentMode() {return $('target-kind').value==='optical'?'optical':$('usb-mode').value;}
  function requiredSpace() {return $('target-kind').value==='usb'?(state.inspected?.extracted_size??currentSource()?.size??0)+128*1024**2:currentSource()?.size||0;}
  function hashIssue() {
    const expected=$('expected-hash').value.trim().toLowerCase();
    if (!expected) return '';
    if (!/^[a-f0-9]{64}$/.test(expected)) return 'Die Hersteller-Prüfsumme muss aus 64 Hex-Zeichen bestehen.';
    if (state.inspected && expected!==String(state.inspected.sha256).toLowerCase()) return 'Prüfsummen stimmen nicht überein. Schreiben ist gesperrt.';
    return '';
  }
  function readyIssue() {
    if (!state.online) return 'Keine Verbindung zum Container.';
    if (activeJob()) return 'Ein Auftrag ist aktiv. Quelle und Ziel bleiben bis zum Abschluss gesperrt.';
    if (state.busy) return 'Bitte warten, die Anfrage wird verarbeitet …';
    if (!currentSource()) return 'Bitte eine ISO im freigegebenen Ordner auswählen.';
    if (!state.inspected || state.inspected.id!==currentSource().id) return 'Die ausgewählte ISO zuerst analysieren und ihre Prüfsumme berechnen.';
    if (hashIssue()) return hashIssue();
    const device=currentDevice();
    if (!device) return 'Bitte ein freigegebenes Ziel auswählen.';
    if (!device.available) return device.reason || 'Das ausgewählte Ziel ist momentan nicht verfügbar.';
    if (device.size>0 && requiredSpace()>device.size) return 'Für den Inhalt der ISO ist auf dem gewählten Ziel zu wenig Platz.';
    if ($('target-kind').value==='usb' && !(state.inspected.usb_modes || []).includes(currentMode())) return 'Die ausgewählte ISO unterstützt diesen USB-Modus nicht.';
    const copies=Number($('copies').value);
    if ($('target-kind').value==='optical' && (!Number.isInteger(copies)||copies<1||copies>20)) return 'Bitte zwischen 1 und 20 Kopien wählen.';
    return '';
  }
  function updateControls() {
    const active=!!activeJob(),locked=state.busy||active||!!state.plan||!state.online;
    $('job-fields').disabled=locked;
    $('inspect').disabled=!currentSource() || locked;
    $('refresh').disabled=state.busy||!!state.plan;
    const issue=readyIssue();
    $('review').disabled=!!issue||!!state.plan;
    $('ready-note').textContent=issue||'Bereit zur Prüfung. Geschrieben wird erst nach deiner Bestätigung.';
    $('next-disc').disabled=state.busy||!state.online;
    updateConfirmation();
  }
  function fillSelect(select, items, placeholder, label) {
    const previous=select.value;
    const fragment=document.createDocumentFragment();
    const first=element('option',placeholder);first.value='';fragment.append(first);
    for (const item of items) {const option=element('option',label(item));option.value=item.id;fragment.append(option);}
    select.replaceChildren(fragment);
    select.value=items.some(item=>item.id===previous)?previous:'';
  }
  function renderSources() {
    const old=$('source').value;
    fillSelect($('source'),state.sources,state.sources.length?'ISO auswählen …':'Keine ISO gefunden',s=>`${s.name} · ${bytes(s.size)}`);
    if ($('source').value!==old) {state.inspected=null;$('expected-hash').value='';}
    $('source-note').textContent=state.sources.length?`${state.sources.length} ISO-Datei${state.sources.length===1?'':'en'} im freigegebenen Ordner.`:'Keine ISO gefunden. Eine .iso-Datei im eingebundenen ISO-Ordner ablegen und aktualisieren.';
    renderSource();
  }
  function renderSource() {
    const source=currentSource(),inspected=state.inspected;
    $('source-name').textContent=source?source.name:'Keine ISO ausgewählt';
    $('source-size').textContent=source?`${bytes(source.size)} · ISO-Abbild`:'—';
    $('actual-hash').textContent=inspected?inspected.sha256:'Noch nicht berechnet';
    const boot=inspected?.boot;
    $('boot-info').textContent=inspected?`Starteinträge: ${Array.isArray(boot)?boot.join(' · ')||'Keine erkannt':boot||'Keine erkannt'}`:'Startinformationen werden beim Prüfen ermittelt.';
    $('source-warnings').textContent=(inspected?.warnings||[]).join(' · ');$('source-warnings').hidden=!$('source-warnings').textContent;
    $('inspect-status').textContent=inspected?'Quelldatei analysiert. SHA-256 wurde berechnet.':'Vor dem Schreiben wird die Quelldatei geprüft.';
    $('inspect-status').className='small '+(inspected?'good':'muted');
    renderModes();renderHash();renderDevice();
  }
  function renderModes() {
    const previous=$('usb-mode').value,modes=state.inspected?.usb_modes || [];
    const fragment=document.createDocumentFragment();
    for (const mode of ['windows-uefi','data'].filter(m=>modes.includes(m))) {const option=element('option',modeLabels[mode]);option.value=mode;fragment.append(option);}
    if (!fragment.childNodes.length) {const option=element('option','ISO zuerst analysieren');option.value='';fragment.append(option);}
    $('usb-mode').replaceChildren(fragment);
    $('usb-mode').value=modes.includes(previous)?previous:(modes.includes('windows-uefi')?'windows-uefi':modes[0]||'');
    renderModeNote();
  }
  function renderModeNote() {$('usb-mode-note').textContent=$('usb-mode').value==='windows-uefi'?'UEFI-Installationsmedium mit FAT32. Große install.wim-Dateien werden passend aufgeteilt. Kein Legacy-BIOS-Modus.':'ISO-Inhalt als Dateien auf exFAT kopieren, z. B. für Programme. Dieser Modus erstellt kein startfähiges Installationsmedium.';}
  function renderDevices() {
    const usb=$('target-kind').value==='usb',devices=state.devices.filter(d=>d.kind===(usb?'usb':'optical'));
    fillSelect($('device'),devices,devices.length?'Ziel auswählen …':'Kein freigegebenes Gerät',d=>`${d.name || d.id}${d.available?'':' · nicht verfügbar'}`);
    $('device-title').textContent=usb?'USB-Ziel':'Laufwerk & Rohling';
    $('device-label').textContent=usb?'Freigegebener USB-Stick':'Freigegebenes Laufwerk';
    $('usb-settings').hidden=!usb;
    $('optical-options').hidden=usb;
    $('options-title').textContent=usb?'Schreiboptionen':'Brennoptionen';
    $('verify-label').textContent=usb?'Geschriebene Dateien überprüfen':'Nach dem Brennen überprüfen';
    $('eject-label').textContent=usb?'Nach Abschluss sicher entfernen':'Nach Abschluss auswerfen';
    $('options-note').textContent=usb?'Die Dateiprüfung vergleicht den kopierten Inhalt. Bei Windows werden die vorbereiteten Installationsdateien geprüft.':'Automatisch verwendet die vom Laufwerk angebotene Geschwindigkeit. Zwischen Kopien wird ein neuer Rohling benötigt.';
    renderDevice();
  }
  function renderDevice() {
    const device=currentDevice(),usb=$('target-kind').value==='usb';
    $('device-note').textContent=device?(device.reason||`${device.id} · ${device.available?'Verfügbar':'Nicht verfügbar'}`):(usb?'Kein Ziel gewählt. Nur ausdrücklich freigegebene USB-Geräte sind beschreibbar.':'Kein Ziel gewählt. Laufwerk durchreichen und einen leeren Rohling einlegen.');
    const medium=device?.media;
    $('device-media').textContent=typeof medium==='object'&&medium!==null?String(medium.type||medium.name||medium.profile||'—'):medium||(usb?'USB-Stick':'—');
    $('device-size').textContent=bytes(device?.size);
    $('device-serial').textContent=device?.serial||'—';
    const source=currentSource();
    $('capacity-note').textContent=source&&device?.size>0?`${bytes(requiredSpace())} benötigt / ${bytes(device.size)} Ziel${requiredSpace()>device.size?' · Zu wenig Platz':''}`:'';
    $('capacity-note').className='small '+(source&&device?.size>0&&requiredSpace()>device.size?'error':'muted');
    const oldSpeed=$('speed').value;
    $('speed').replaceChildren(Object.assign(element('option','Automatisch'),{value:'auto'}));
    for (const speed of device?.speeds||[]) {const value=typeof speed==='object'?speed.value:speed;const label=typeof speed==='object'?speed.label||`${value}×`:`${value}×`;$('speed').append(Object.assign(element('option',label),{value:String(value)}));}
    if ([...$('speed').options].some(o=>o.value===oldSpeed)) $('speed').value=oldSpeed;
    updateControls();
  }
  function renderHash() {
    const expected=$('expected-hash').value.trim(),issue=hashIssue();
    $('hash-status').textContent=issue||(expected?(state.inspected?'Prüfsummen stimmen überein.':'Die ISO muss zunächst analysiert werden.'):'Ohne Hersteller-Prüfsumme wird die Quelle nur für den Schreibauftrag erfasst.');
    $('hash-status').className='small '+(issue?'error':expected&&state.inspected?'good':'muted');
    $('expected-hash').setAttribute('aria-invalid',String(!!issue));updateControls();
  }
  async function loadState() {
    if (state.busy||state.plan) return;
    state.busy=true;updateControls();
    try {
      const payload=await api('/api/state');
      state.csrf=payload.csrf;state.sources=payload.sources||[];state.devices=payload.devices||[];state.jobs=payload.jobs||[];
      try {new Intl.DateTimeFormat('de-DE',{timeZone:payload.timezone||'Europe/Berlin'}).format();timeZone=payload.timezone||'Europe/Berlin';} catch {timeZone='Europe/Berlin';}
      $('version').textContent=`v${payload.version || 'unbekannt'}`;
      $('build-date').textContent=payload.build_date?`Build: ${date(payload.build_date)}`:'';
      $('version').title=payload.revision?`Revision ${payload.revision}`:'';
      renderSources();renderDevices();renderJobs();notice('');
    } catch (error) {notice(error.message);} finally {state.busy=false;updateControls();}
  }
  async function inspectSource() {
    const source=currentSource();if(!source||state.busy||activeJob())return;
    const sequence=++state.inspectSequence;state.busy=true;state.inspected=null;notice('');updateControls();
    $('actual-hash').textContent='Wird berechnet …';$('inspect-status').textContent='ISO wird gelesen und SHA-256 berechnet. Bei großen Abbildern kann das einige Minuten dauern.';
    try {const info=await api(`/api/source?id=${encodeURIComponent(source.id)}`);if(sequence!==state.inspectSequence)return;state.inspected=info;renderSource();}
    catch(error){notice(error.message);$('actual-hash').textContent='Prüfung fehlgeschlagen';$('inspect-status').textContent='Quelle konnte nicht geprüft werden.';}
    finally{state.busy=false;updateControls();}
  }
  function showView(view) {
    state.view=view;$('write-view').hidden=view!=='write';$('history-view').hidden=view!=='history';$('page-title').textContent=view==='history'?'Auftragsverlauf':'ISO schreiben';
    document.querySelectorAll('[data-view]').forEach(button=>{const selected=button.dataset.view===view;button.classList.toggle('selected',selected);if(selected)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');});
  }
  function renderHistory() {
    const signature=JSON.stringify(state.jobs.map(j=>[j.id,j.status,j.phase,j.finished_at,j.error,j.copy]));
    if(signature===state.lastHistory)return;state.lastHistory=signature;
    const fragment=document.createDocumentFragment();
    if(!state.jobs.length)fragment.append(element('p','Noch keine Aufträge vorhanden.','empty'));
    for(const job of state.jobs){
      const row=element('article',undefined,'history-item'),details=element('div');
      details.append(element('h3',objectName(job.source)));
      details.append(element('p',`${modeLabels[job.mode]||job.mode||'Medium'} · ${objectName(job.device)}`,'small muted'));
      const result=element('p'),badge=element('span',statusLabels[job.status]||job.status,'badge');badge.dataset.status=job.status;result.append(badge,element('span',date(job.started_at),'small muted'));details.append(result);
      const actions=element('div',undefined,'history-actions'),open=element('button','Details');open.type='button';open.addEventListener('click',()=>{state.selectedJob=job.id;showView('write');renderJob();$('job-panel').scrollIntoView({block:'start',behavior:'smooth'});});
      const link=element('a','Protokoll','button');link.href=`/api/jobs/${encodeURIComponent(job.id)}/log`;link.download=`xelavie-burner-${job.id}.log`;actions.append(open,link);row.append(details,actions);fragment.append(row);
    }
    $('history-list').replaceChildren(fragment);
  }
  function renderJob() {
    const job=state.jobs.find(j=>j.id===state.selectedJob)||activeJob()||state.jobs[0];
    $('job-panel').hidden=!job;if(!job)return;
    $('job-title').textContent=objectName(job.source);
    $('job-status').textContent=statusLabels[job.status]||job.status;$('job-status').dataset.status=job.status;
    $('job-detail').textContent=`${modeLabels[job.mode]||job.mode||'Medium'} · ${objectName(job.device)}`;
    $('job-phase').textContent=phaseLabels[job.phase]||job.phase||statusLabels[job.status]||'—';
    const known=typeof job.progress==='number'&&Number.isFinite(job.progress);
    if(known){const progress=Math.max(0,Math.min(100,job.progress));$('job-progress').value=progress;$('job-percent').textContent=`${Math.round(progress)} %`;}
    else{$('job-progress').removeAttribute('value');$('job-percent').textContent=activeStatuses.has(job.status)?'In Arbeit':'—';}
    $('job-progress').hidden=!activeStatuses.has(job.status)&&!known;
    $('job-copy').textContent=job.mode==='optical'?`Disc ${job.copy||1} von ${job.copies||1}`:'USB-Medium';
    $('job-error').textContent=job.error||'';$('job-error').hidden=!job.error;
    $('next-disc-box').hidden=job.status!=='waiting_media';$('next-disc').dataset.job=job.id;
    document.querySelector('.job-persistence').hidden=!activeStatuses.has(job.status);
    const log=$('job-log'),bottom=log.scrollHeight-log.scrollTop-log.clientHeight<35;
    const content=Array.isArray(job.logs)?job.logs.join('\n'):String(job.logs||'Noch keine Protokolleinträge.');
    if(log.textContent!==content){log.textContent=content;if(bottom)log.scrollTop=log.scrollHeight;}
    $('job-download').href=`/api/jobs/${encodeURIComponent(job.id)}/log`;$('job-download').download=`xelavie-burner-${job.id}.log`;
    $('job-time').textContent=`Start: ${date(job.started_at)}${job.finished_at?' · Ende: '+date(job.finished_at):''}`;
    $('job-report').replaceChildren(fact('Quelle',objectName(job.source)),fact('SHA-256',job.source?.sha256||'—'),fact('Ziel',objectName(job.device)),fact('Seriennummer',job.device?.serial||'—'),fact('Gewählte Geschwindigkeit',job.mode==='optical'?(job.speed==='auto'?'Automatisch':job.speed?job.speed+'×':'—'):'—'),fact('Überprüfung',job.verify===true?'Aktiviert':job.verify===false?'Deaktiviert':'—'));
    $('job-results').replaceChildren(...(job.results||[]).map(result=>element('p',`${job.mode==='optical'?'Disc '+(result.copy||1):'USB'} · ${result.result==='completed'?'Geschrieben':result.result||'—'} · ${result.verified?'Überprüfung erfolgreich':'Keine Überprüfung'} · ${date(result.finished_at)}`)));
  }
  function renderJobs() {renderHistory();renderJob();updateControls();}
  async function pollJobs() {
    if(state.polling)return;state.polling=true;
    try{const response=await api('/api/jobs');state.jobs=Array.isArray(response)?response:response.jobs||[];renderJobs();}
    catch{ /* Connection status is visible; never infer that a job stopped. */ }
    finally{state.polling=false;}
  }
  function fact(label,value){const row=element('div');row.append(element('dt',label),element('dd',value));return row;}
  async function planJob(event) {
    event.preventDefault();if(readyIssue()||state.plan)return;
    state.busy=true;notice('');updateControls();
    const source=currentSource(),device=currentDevice(),mode=currentMode();
    const request={source:source.id,device:device.id,mode,speed:$('speed').value,verify:$('verify').checked,eject:$('eject').checked,copies:mode==='optical'?Number($('copies').value):1,expected_sha256:$('expected-hash').value.trim().toLowerCase()||state.inspected.sha256};
    try{
      const plan=await api('/api/plan',request);
      if(!plan.token||!plan.confirmation)throw new Error('Der Server hat keinen vollständigen Bestätigungsplan geliefert. Es wurde nichts gestartet.');
      state.plan={...plan,request,localSource:source,localDevice:device};
      $('review-title').textContent=mode==='optical'?'Brennauftrag bestätigen':'USB-Schreibauftrag bestätigen';
      $('review-note').textContent='Bitte Quelle und Ziel noch einmal prüfen. Der Server kontrolliert beides beim Start erneut.';
      $('review-facts').replaceChildren(fact('Quelle',objectName(plan.source||source)),fact('SHA-256',plan.source?.sha256||state.inspected.sha256),fact('Größe',bytes(source.size)),fact('Ziel',objectName(plan.device||device)),fact('Gerätepfad',device.id),fact('Seriennummer',device.serial||'—'),fact('Modus',modeLabels[mode]),fact('Kopien',request.copies),fact('Prüfung',request.verify?'Aktiviert':'Deaktiviert'),fact('Geschwindigkeit',mode==='optical'?(request.speed==='auto'?'Automatisch':request.speed+'×'):'—'));
      $('review-summary').textContent=typeof plan.summary==='string'?plan.summary:'';
      $('erase-warning').hidden=mode==='optical';$('confirmation-phrase').textContent=plan.confirmation;$('confirmation').value='';
      $('review-dialog').showModal();$('confirmation').focus();
    }catch(error){notice(error.message);}finally{state.busy=false;updateControls();}
  }
  function planExpiry() {if(!state.plan)return 0;const expiry=state.plan.expires_at;return typeof expiry==='number'?(expiry<1e12?expiry*1000:expiry):Date.parse(expiry);}
  function updateConfirmation() {
    if(!state.plan){$('confirm-start').disabled=true;return;}
    const expired=Number.isFinite(planExpiry())&&Date.now()>=planExpiry();
    const matches=$('confirmation').value===state.plan.confirmation;
    $('confirm-start').disabled=!matches||expired||state.busy||!state.online||!!activeJob();
    $('confirm-status').textContent=expired?'Die Prüfung ist abgelaufen. Bitte zurückgehen und den Auftrag erneut prüfen.':state.busy?'Auftrag wird übergeben …':!state.online?'Keine Verbindung zum Container.':activeJob()?'Es läuft bereits ein Auftrag.':matches?'Bestätigung stimmt überein.':`Exakt eingeben · gültig bis ${date(state.plan.expires_at)}`;
  }
  function closeReview(){if(state.busy)return;$('review-dialog').close();state.plan=null;$('confirmation').value='';updateControls();}
  async function startJob(event){
    event.preventDefault();updateConfirmation();if($('confirm-start').disabled||!state.plan)return;
    const plan=state.plan;state.busy=true;notice('');updateControls();
    try{const job=await api('/api/jobs',{token:plan.token,confirmation:$('confirmation').value});state.jobs=[job,...state.jobs.filter(j=>j.id!==job.id)];state.selectedJob=job.id;renderJobs();$('job-panel').scrollIntoView({block:'start',behavior:'smooth'});}
    catch(error){notice(`${error.message}\nNicht erneut bestätigen: Der Auftragsstatus wird jetzt abgefragt.`);await pollJobs();}
    finally{state.plan=null;state.busy=false;$('review-dialog').close();$('confirmation').value='';renderJobs();}
  }
  async function nextDisc(){
    const id=$('next-disc').dataset.job;if(!id||state.busy||!state.online)return;
    state.busy=true;notice('');updateControls();
    try{const job=await api(`/api/jobs/${encodeURIComponent(id)}/continue`,{});state.jobs=state.jobs.map(j=>j.id===id?job:j);renderJobs();}
    catch(error){notice(error.message);await pollJobs();}finally{state.busy=false;updateControls();}
  }
  $('refresh').addEventListener('click',loadState);
  $('inspect').addEventListener('click',inspectSource);
  $('source').addEventListener('change',()=>{state.inspectSequence++;state.inspected=null;$('expected-hash').value='';$('usb-mode').value='';notice('');renderSource();});
  $('device').addEventListener('change',()=>{notice('');renderDevice();});
  $('target-kind').addEventListener('change',()=>{notice('');$('device').value='';renderDevices();});
  $('usb-mode').addEventListener('change',()=>{renderModeNote();updateControls();});
  $('expected-hash').addEventListener('input',renderHash);
  $('copies').addEventListener('input',updateControls);
  $('write-form').addEventListener('submit',planJob);
  $('confirm-form').addEventListener('submit',startJob);
  $('confirmation').addEventListener('input',updateConfirmation);
  $('close-review').addEventListener('click',closeReview);
  $('cancel-review').addEventListener('click',closeReview);
  $('review-dialog').addEventListener('cancel',event=>{event.preventDefault();closeReview();});
  $('review-dialog').addEventListener('click',event=>{if(event.target===$('review-dialog')){const box=$('review-dialog').getBoundingClientRect();if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)closeReview();}});
  $('next-disc').addEventListener('click',nextDisc);
  document.querySelectorAll('[data-view]').forEach(button=>button.addEventListener('click',()=>showView(button.dataset.view)));
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)pollJobs();});
  setInterval(()=>{pollJobs();updateConfirmation();},2000);
  loadState();
})();
