class HabsPlaylists extends HTMLElement {
  set hass(value) {
    this.ha=value;
    if(!this.shadowRoot)this.init();
  }
  el(id){return this.shadowRoot.getElementById(id)}
  init(){
    this.attachShadow({mode:"open"}).innerHTML=`
    <style>
    :host{display:block;height:100%;overflow:auto;background:var(--primary-background-color);color:var(--primary-text-color);font:14px/1.5 var(--paper-font-body1_-_font-family,system-ui)}
    *{box-sizing:border-box}header,.bar,.row,footer{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
    header{padding:12px 18px;border-bottom:1px solid var(--divider-color);background:var(--card-background-color);font-size:19px;font-weight:600}
    main{margin:auto;max-width:1160px;padding:22px 18px 72px}section,details,footer{border:1px solid var(--divider-color);background:var(--card-background-color);border-radius:15px;padding:16px}
    summary{cursor:pointer;font-weight:600}button,select,input{font:inherit;color:inherit;border-radius:9px;border:1px solid var(--divider-color);background:var(--card-background-color);padding:9px 12px;min-width:0}
    button,select,input[type=checkbox]{cursor:pointer}button:hover{border-color:var(--primary-color)}button:disabled{opacity:.45;cursor:default}
    button.primary{background:#1455ad;color:white;border-color:transparent;font-weight:600}
    input[type=checkbox]{width:18px;height:18px;accent-color:#1455ad;flex-shrink:0}
    .grow{flex:1 1 150px}.muted,small{color:var(--secondary-text-color)}.bar{margin:14px 0}
    #list{max-height:49vh;overflow:auto} .row{padding:9px 4px;border-bottom:1px solid var(--divider-color);flex-wrap:nowrap}
    .row input[type=text]{flex:1;width:0}label{display:flex;align-items:center;gap:8px;overflow-wrap:anywhere}
    .row small{width:25%;overflow-wrap:anywhere}#msg{min-height:24px;margin:12px 0}
    footer{position:sticky;bottom:8px;margin-top:14px;box-shadow:0 3px 16px #0001}
    [hidden]{display:none!important}#link{width:100%;margin-top:10px}h2{font-size:17px;margin:0}
    @media(max-width:600px){main{padding:12px 8px 70px}section,details,footer{padding:12px}.row small{display:none}select{max-width:100%}#category{width:100%}.bar{gap:6px}.row{gap:4px}}
    </style>
    <header><button id="menu" aria-label="Menu">☰</button> Habs Playlists <span class="grow"></span><button id="copy">Copy TiviMate link</button></header>
    <main><details id="source"><summary id="title">Playlist source</summary>
    <div class="bar"><select id="kind" aria-label="Source type"><option value="current">Reload saved playlist</option><option value="original">Original setup source</option><option value="file">Upload M3U / M3U8</option><option value="url">M3U URL</option><option value="xtream">Xtream Codes</option></select>
    <input class="grow" hidden id="file" type="file" accept=".m3u,.m3u8" aria-label="M3U file">
    <input class="grow" hidden type="password" autocomplete="off" id="url" placeholder="Private playlist URL" aria-label="Playlist URL">
    <input class="grow" hidden id="server" placeholder="https://provider:port" aria-label="Xtream server">
    <input hidden id="user" autocomplete="off" placeholder="Username" aria-label="Username">
    <input hidden type="password" autocomplete="new-password" id="password" placeholder="Password" aria-label="Password">
    <button id="load">Preview source</button></div>
    <div class="muted">One active playlist. Saving a new source replaces the last custom selection. The original setup source stays available. Use trusted sources only. Credentials are stored locally with your Home Assistant configuration.</div></details>
    <details id="output" style="margin-top:12px"><summary>Output M3U URL</summary>
    <p class="muted">Choose a path on this server. Anyone who guesses the link can access your channels. Use a long, unique name and keep it on your trusted network.</p>
    <form id="outputForm" class="bar" inert>
    <input id="alias" class="grow" maxlength="240" autocomplete="off" placeholder="my-private-name.m3u" aria-label="Custom playlist path">
    <button id="generate" type="button">Generate</button>
    <button id="reset" type="button">Use original</button>
    <button class="primary" id="setUrl" type="submit">Save URL</button></form>
    <div id="previewUrl" style="overflow-wrap:anywhere"></div>
    <p class="muted">The original private link always works. Changing or removing a custom link retires its previous stream links. Update TiviMate if using a custom URL.</p>
    <div id="outputStatus" role="status"></div></details>
    <input hidden readonly id="link" aria-label="Private TiviMate link">
    <div id="msg" role="status"></div>
    <div id="editor" hidden><section>
    <div class="bar"><h2 class="grow">Channel selection</h2><button id="preset">Hockey defaults</button><button id="all">All channels</button><button id="none">Clear all</button></div>
    <div class="bar"><select id="category" aria-label="Category" class="grow"></select><input id="query" type="search" class="grow" placeholder="Search channels or groups" aria-label="Search"><label><input id="only" type="checkbox">Selected only</label></div>
    <div class="bar"><span class="grow" id="count"></span><button id="include">Include matches</button><button id="exclude">Exclude matches</button></div>
    <small>Edit a channel name in its field. Clear it to restore the provider name.</small>
    <div id="list"></div>
    <div class="bar"><button id="prev">Previous</button><span id="page" class="grow"></span><button id="next">Next</button></div></section>
    <footer><strong class="grow" id="total"></strong><button id="undo">Discard edits</button><button class="primary" id="save">Save playlist</button></footer></div></main>`;
    const $=id=>this.el(id);
    $('menu').onclick=()=>this.dispatchEvent(new CustomEvent('hass-toggle-menu',{bubbles:true,composed:true}));
    $('kind').onchange=()=>{for(const id of ['file','url','server','user','password'])$(id).hidden=$('kind').value!==(['server','user','password'].includes(id)?'xtream':id)};
    $('load').onclick=()=>this.preview($('kind').value);
    $('undo').onclick=()=>this.preview('current');
    $('save').onclick=()=>this.save();
    $('output').ontoggle=()=>{if($('output').open&&!this.output)this.outputRequest('output')};
    $('alias').oninput=()=>this.previewUrl();
    $('generate').onclick=()=>{
      const bytes=crypto.getRandomValues(new Uint8Array(16));
      $('alias').value='habs-'+Array.from(bytes,n=>n.toString(16).padStart(2,'0')).join('')+'.m3u';
      this.previewUrl();
    };
    $('reset').onclick=()=>{ $('alias').value='';this.previewUrl() };
    $('outputForm').onsubmit=e=>{
      e.preventDefault();
      if(this.output?.path&&!confirm('Replace the current custom URL? Players using it will need the new link.'))return;
      this.outputRequest('set_output');
    };
    $('copy').onclick=async()=>{
      try {
        const r=await this.ha.callWS({type:'call_service',domain:'habs_hockey',service:'get_playlist',return_response:true});
        const url=r.response.url;
        try{await navigator.clipboard.writeText(url);this.msg("Private link copied. Keep it on your trusted network.")}
        catch{ $('link').hidden=false;$('link').value=url;$('link').select();this.msg("Copy the selected private link. It will hide when you leave the field.");$('link').onblur=()=>{$('link').value='';$('link').hidden=true}}
      }catch{this.msg("Unable to retrieve the link. Check integration status.")}
    };
    for(const id of ['query','category','only'])$(id).oninput=()=>this.render(0);
    for(const id of ['all','none','preset'])$(id).onclick=()=>{
      this.p.mode=id==='preset'?'hockey':id;this.p.groups={};this.p.channels={};this.change();this.render(0)
    };
    for(const id of ['include','exclude'])$(id).onclick=()=>{
      const flag=id==='include',g=$('category').value;
      if(g&&!$('query').value.trim()&&!$('only').checked){
        Object.defineProperty(this.p.groups,g,{value:flag,writable:true,enumerable:true,configurable:true});
        for(const r of this.rows)if(r[2]===g)delete this.p.channels[r[0]];
      }else for(const r of this.filtered)this.p.channels[r[0]]=flag;
      this.change();this.render(0)
    };
    $('prev').onclick=()=>this.render(this.page-1);
    $('next').onclick=()=>this.render(this.page+1);
    this.preview('current');
  }
  previewUrl(){
    if(!this.output)return;
    const input=this.el('alias').value.trim(),base=this.output.origin;
    let path=input.startsWith(base+'/')?input.slice(base.length):input;
    if(path&&!path.startsWith('/'))path='/'+path;
    if(path&&!/\.m3u8?$/i.test(path))path+='.m3u';
    this.el('previewUrl').textContent=path?'Preview · '+base+path:'Original private URL · Use Copy TiviMate link to retrieve it.';
    this.el('outputStatus').textContent='';
    this.el('setUrl').disabled=path===this.output.path;
  }
  async outputRequest(action){
    const form=this.el('outputForm'),status=this.el('outputStatus');
    form.inert=true;
    try{
      this.output=await this.ha.callApi('POST','habs_hockey/playlist',{action,path:this.el('alias').value});
      this.el('alias').value=this.output.path;
      this.previewUrl();
      if(action==='set_output')status.textContent='Saved. Copy TiviMate link now uses this address.';
    }catch{status.textContent='Check the server address and path. Use letters, numbers, underscores, slashes and hyphens. Leave blank to restore the original.'}
    finally{form.inert=false}
  }
  msg(s){this.el('msg').textContent=s}
  busy(b){for(const id of ['editor','source'])this.el(id).inert=b}
  async preview(kind){
    if(this.dirty&&!confirm("Discard unsaved playlist edits?"))return;
    const $=id=>this.el(id);
    this.busy(true);this.msg('Reading playlist…');
    try {
      const body={kind};
      if(kind==='file'){
        const f=$('file').files[0];
        if(!f||f.size>24*1024*1024)throw Error();
        body.text=await f.text()
      }
      if(kind==='url')body.url=$('url').value;
      if(kind==='xtream')for(const k of ['server','user','password'])body[k]=$(k).value;
      const data=await this.ha.callApi('POST','habs_hockey/playlist',body);
      this.rows=data.rows;this.token=data.token;
      this.p={mode:'hockey',channels:{},groups:{},names:{},...data.policy};
      for(const field of ['channels','names','groups']){
        const available=new Set(this.rows.map(r=>r[field==='groups'?2:0]));
        for(const k of Object.keys(this.p[field]))if(!available.has(k))delete this.p[field][k]
      }
      this.dirty=kind!=='current';
      $('category').replaceChildren(new Option('All categories',''));
      for(const g of [...new Set(this.rows.map(r=>r[2]))].sort())$('category').add(new Option(g,g));
      $('query').value='';$('only').checked=false;
      $('title').textContent='Playlist source · '+({file:'Uploaded file',url:'M3U URL',xtream:'Xtream Codes',original:'Original setup'}[data.kind]);
      $('source').open=false;$('editor').hidden=false;
      for(const id of ['url','password','user','file','server'])$(id).value='';
      $('kind').value='current';$('kind').onchange();
      this.msg(this.dirty?'Preview only. Save to publish changes.':'Editing the saved playlist. Changes stay private until you save.');
      this.render(0)
    }catch{
      $('source').open=true;
      this.msg('Unable to load channels. Choose a file or check your provider. The saved playlist is unchanged.')
    }finally{this.busy(false)}
  }
  selected([k,,g,def]){
    return this.p.channels[k]??(Object.hasOwn(this.p.groups,g)?this.p.groups[g]:this.p.mode==='hockey'?def:this.p.mode==='all')
  }
  change(){this.dirty=true;this.msg('Unsaved changes');this.total()}
  total(){
    const n=this.rows.filter(r=>this.selected(r)).length;
    this.el('total').textContent=n.toLocaleString()+' of '+this.rows.length.toLocaleString()+' selected';
    this.el('save').disabled=!this.dirty||!n;this.el('undo').disabled=!this.dirty
  }
  render(page){
    const $=id=>this.el(id),g=$('category').value,q=$('query').value.toLowerCase().trim();
    this.filtered=this.rows.filter(r=>(!g||r[2]===g)&&(!$('only').checked||this.selected(r))&&(!q||[r[1],r[2],this.p.names[r[0]]].join(' ').toLowerCase().includes(q)));
    const count=this.filtered.length,pages=Math.max(1,Math.ceil(count/60));
    this.page=Math.min(Math.max(page,0),pages-1);
    $('count').textContent=count.toLocaleString()+' matches';
    $('page').textContent='Page '+(this.page+1)+' / '+pages;
    $('prev').disabled=!this.page;$('next').disabled=this.page>=pages-1;
    $('list').replaceChildren();$('list').scrollTop=0;
    for(const r of this.filtered.slice(this.page*60,this.page*60+60)){
      const [key,name,group]=r,row=document.createElement('div'),check=document.createElement('input'),text=document.createElement('input'),cat=document.createElement('small');
      row.className='row';check.type='checkbox';check.checked=this.selected(r);check.setAttribute('aria-label','Include '+name);
      check.onchange=()=>{this.p.channels[key]=check.checked;this.change();if($('only').checked)this.render(this.page)};
      text.type='text';text.value=this.p.names[key]||name;text.placeholder=name;text.maxLength=160;text.setAttribute('aria-label','Name for '+name);
      text.oninput=()=>{const v=text.value.trim();if(v&&v!==name)this.p.names[key]=v;else delete this.p.names[key];this.change()};
      cat.textContent=group;row.append(check,text,cat);$('list').append(row)
    }
    this.total()
  }
  async save(){
    this.busy(true);
    try{
      const result=await this.ha.callApi('POST','habs_hockey/playlist',{action:'save',token:this.token,policy:this.p});
      this.dirty=false;this.token=result.token;this.p=result.policy;this.render(this.page);
      this.msg('Saved '+result.count+' channels. Refresh the existing playlist in TiviMate. Your link stays the same.')
    }catch{this.msg('Save failed. Reload the saved playlist and try again.')}finally{this.busy(false)}
  }
}
if(!customElements.get('habs-playlists'))customElements.define('habs-playlists',HabsPlaylists);
