'use strict';

const byId = (id) => document.getElementById(id);
const variants = byId('variants');
const editor = byId('editor');
const dialogBody = byId('dialog-body');
const storageKey = 'project-team-module:workspace:v1';
let catalog, workspace;
let detailView = 'roles';
let matchGeneration = 0;
let modelRequest = 0;
let modelInfo = null;
let selectedModel = '';
const analyses = new Map();
const modelKey = 'project-team-module:language-model:v1';
const sections = ['compare','people','projects'];

let roleNames, typeNames;
let revision = 0;
let storageAvailable = true;
const explanations = new Map();

function node(tag, text, className) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined && text !== null) el.textContent = text;
  return el;
}
function btn(label, action, className = 'btn') {
  const el = node('button', label, className);
  el.type = 'button';
  el.addEventListener('click', action);
  return el;
}
function paragraph(text, cls = 'thin') { return node('p', text, cls); }
function textField(label, value, max = 100, required = true) {
  const wrap = node('label', null, 'field');
  const input = node('input');
  input.type = 'text'; input.value = value; input.required = required; input.maxLength = max;
  wrap.append(node('span', label), input);
  return {wrap, input};
}
function selectField(label, choices, value) {
  const wrap = node('label', null, 'field');
  const input = node('select');
  for (const [key, title] of choices) {
    const option = node('option', title);
    option.value = key;
    input.append(option);
  }
  input.value = value;
  wrap.append(node('span', label), input);
  return {wrap, input};
}
function checks(title, options, selected) {
  const group = node('fieldset');
  group.append(node('legend', title));
  const grid = node('div', null, 'checks');
  const inputs = [];
  for (const [id, name, hint] of options) {
    const label = node('label', null, 'check');
    const input = node('input');
    input.type = 'checkbox'; input.value = id; input.checked = selected.includes(id);
    if (hint) label.title = hint;
    inputs.push(input);
    label.append(input, node('span', name)); grid.append(label);
  }
  group.append(grid);
  if (!options.length) group.append(paragraph('Пока нет участников. Добавьте их в разделе «Участники».'));
  return {group, inputs, values: () => inputs.filter(el => el.checked).map(el => el.value)};
}
function formError(form, text) {
  let p = form.querySelector('.form-error');
  if (!p) { p = paragraph('', 'form-error'); p.setAttribute('role', 'alert'); form.prepend(p); }
  p.textContent = text; p.scrollIntoView({block:'nearest'});
}
function openEditor(title, content) {
  byId('dialog-title').textContent = title;
  dialogBody.replaceChildren(content);
  if (!editor.open) editor.showModal();
  const first = content.querySelector('input,select,button'); if (first) first.focus();
}
function actions(save = 'Сохранить') {
  const wrap = node('div', null, 'buttons');
  const submit = node('button', save, 'btn primary'); submit.type = 'submit';
  wrap.append(btn('Отмена', () => editor.close()), submit);
  return wrap;
}
function toast(text) {
  const p = byId('notice'); p.textContent = text; p.hidden = !text;
}
async function api(path, body, signal) {
  const response = await fetch(path, body === undefined ? {signal} : {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body), signal
  });
  let data;
  try { data = await response.json(); } catch { throw new Error('Локальный сервер вернул нечитаемый ответ.'); }
  if (!response.ok) throw new Error(typeof data.error === 'string' ? data.error : 'Сервер не принял данные. Проверьте поля.');
  return data;
}
const personName = (id) => workspace.people.find(person => person.id === id)?.name || id;
const formatRoles = (ids) => ids.map(id => roleNames.get(id) || id).join(', ');
const formatPeople = (ids) => ids.map(personName).join(', ');
const splitSkills = (value) => Array.from(new Set(value.split(',').map(x => x.trim()).filter(Boolean)));
function demo() {
  return {
    schema:1, example:true, stage:'Разработка прототипа', required_roles:['plant','monitor','implementer','coordinator'], required_skills:['Прототипирование'],
    people:[
      {id:'olga',name:'Ольга',roles:['plant'],type:'ILE',skills:['Интервью'],available:true},
      {id:'ivan',name:'Иван',roles:['implementer'],type:'SEI',skills:['Прототипирование'],available:true},
      {id:'maria',name:'Мария',roles:['coordinator'],type:'LSE',skills:['Планирование'],available:true},
      {id:'vera',name:'Вера',roles:['monitor'],type:'ESI',skills:['Прототипирование'],available:true}
    ].map(p=>({...p,roleSource:'Учебный пример',typeSource:'Учебный пример'})),
    projects:[
      {id:'prototype',name:'Лаборатория прототипа',required_roles:['plant','monitor','implementer'],required_skills:['Прототипирование'],members:['olga','vera'],capacity:4},
      {id:'research',name:'Исследование продукта',required_roles:['plant','monitor','resource'],required_skills:['Интервью'],members:['vera'],capacity:3}
    ],
    variants:[{name:'Состав А',members:['olga','ivan','maria']},{name:'Состав Б',members:['olga','vera','maria']}]
  };
}
function parseSaved(raw) {
  const s = JSON.parse(raw);
  if (!s || s.schema !== 1 || !Array.isArray(s.people) || !Array.isArray(s.variants) || s.variants.length !== 2 ||
      typeof s.stage !== 'string' || !Array.isArray(s.required_roles) || !Array.isArray(s.required_skills)) throw new Error('Формат данных не поддерживается.');
  const keys = new Set();
  for (const person of s.people) {
    if (!person || typeof person.id !== 'string' || keys.has(person.id) || typeof person.name !== 'string' ||
        !Array.isArray(person.roles) || !Array.isArray(person.skills)) throw new Error('Повреждён профиль участника.');
    keys.add(person.id);
  }
  for (const group of s.variants) if (!group || typeof group.name !== 'string' || !Array.isArray(group.members) ||
      group.members.some(id => !keys.has(id))) throw new Error('Повреждён состав.');
  if (!Array.isArray(s.projects)) {
    s.projects=[{id:'current-stage',name:s.stage,required_roles:[...s.required_roles],
      required_skills:[...s.required_skills],members:[...s.variants[0].members],capacity:null}];
  }
  if(s.projects.some(p=>!p || typeof p.name!=='string' || typeof p.id!=='string' ||
      !Array.isArray(p.required_roles) || !Array.isArray(p.required_skills) || !Array.isArray(p.members) ||
      p.members.some(id=>!keys.has(id)))) throw new Error('Повреждён список проектов.');
  return s;
}
function save() {
  workspace.example = false;
  try { localStorage.setItem(storageKey, JSON.stringify(workspace)); storageAvailable = true; }
  catch { storageAvailable = false; toast('Изменения доступны до закрытия вкладки. Браузер заблокировал локальное сохранение.'); }
  byId('storage-status').textContent = storageAvailable ? 'Сохранено в браузере' : 'Только в этой вкладке';
}
function commit() {
  save(); editor.close(); renderPeople(); renderProjects(); refresh();
}
function showView(key) {
  const active=sections.includes(key)?key:'compare';
  for(const view of sections) {
    byId(view+'-view').hidden=view!==active;
    const tab=byId('nav-'+view);
    if(view===active) tab.setAttribute('aria-current','page'); else tab.removeAttribute('aria-current');
  }
  document.title = active === 'compare' ? 'Программный модуль формирования проектных команд на основе комплексной оценки (методики Р. Белбина и деловой соционики)' : (active === 'people' ? 'Участники' : 'Проекты для участника') + ' | Проектные команды';
  window.scrollTo(0,0);
}
function navigate(view) {
  if(location.hash==='#'+view) showView(view);
  else location.hash=view;
}
function stageEditor() {
  const form = node('form');
  const title = textField('Название этапа',workspace.stage);
  const roles = checks('Роли, необходимые на этапе',catalog.roles.map(r=>[r.id,r.label,r.description]),workspace.required_roles);
  const skills = textField('Обязательные навыки через запятую',workspace.required_skills.join(', '),350,false);
  form.append(title.wrap,roles.group,skills.wrap,actions());
  form.addEventListener('submit', event=>{
    event.preventDefault();
    if (!title.input.value.trim()) { formError(form,'Укажите название этапа.'); return; }
    workspace.stage=title.input.value.trim(); workspace.required_roles=roles.values(); workspace.required_skills=splitSkills(skills.input.value);
    commit();
  });
  openEditor('Условия этапа',form);
}
function suggestionEditor() {
  const form = node('form');
  const size = textField('Число участников в одном составе', '', 2);
  size.input.type = 'number';
  size.input.min = '1';
  size.input.max = String(Math.min(48, Math.max(1, workspace.people.length)));
  const available = workspace.people.filter(p => p.available === true).length;
  size.input.value = String(Math.min(Math.max(1, available), Math.max(2, workspace.variants[0].members.length)));
  const fixed = checks('Кого обязательно включить', workspace.people.filter(p=>p.available===true).map(p=>[p.id,p.name]), []);
  const status = paragraph('', 'text-note');
  status.setAttribute('role', 'status');
  const preview = node('div', null, 'preview-list');
  const calculate = node('button', 'Найти варианты', 'btn primary');
  calculate.type = 'submit';
  const controls = node('div', null, 'buttons');
  controls.append(btn('Отмена', () => editor.close()), calculate);
  form.append(paragraph('Модуль ищет доступных участников с нужными ролями и навыками. Сначала выберите размер команды, затем отметьте результаты для сравнения.'),
    size.wrap, fixed.group, controls, status, preview);
  let generation = 0;
  form.addEventListener('input', (event) => {
    if (event.target !== size.input && !fixed.inputs.includes(event.target)) return;
    generation++;
    preview.replaceChildren(); status.textContent = ''; calculate.disabled = false;
  });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const at = ++generation;
    calculate.disabled = true;
    preview.replaceChildren(); status.textContent = 'Сравниваем доступные сочетания…';
    try {
      const data = await api('/api/suggest', {
        required_roles: workspace.required_roles,
        required_skills: workspace.required_skills,
        members: workspace.people,
        size: Number(size.input.value), fixed_members: fixed.values()
      });
      if (at !== generation || !form.isConnected || !editor.open) return;
      const choices = data.variants.slice(0, 2);
      status.textContent = data.note || (choices.length ? 'Выберите варианты для сравнения.' : 'Подходящих вариантов нет.');
      if (!choices.length) return;
      const selected = [];
      const apply = btn('Применить выбранные составы', () => {
        choices.forEach((choice, index) => {
          if (!selected[index].checked) return;
          workspace.variants[index] = {
            name: 'Подбор ' + (index === 0 ? 'А' : 'Б'),
            members: [...choice.members]
          };
        });
        commit();
      }, 'btn primary');
      choices.forEach((choice, index) => {
        const row = node('div', null, 'suggestion');
        const label = node('label', null, 'check');
        const box = node('input'); box.type = 'checkbox'; box.checked = true;
        selected.push(box);
        label.append(box, node('span', 'Применить как вариант ' + (index === 0 ? 'А' : 'Б')));
        row.append(label, paragraph(formatPeople(choice.members), 'wrap'),
          paragraph('Роли: ' + choice.covered_roles + ' из ' + choice.total_roles +
            '. Навыки: ' + choice.covered_skills + ' из ' + choice.total_skills + '.'));
        if(Number.isFinite(choice.reserve_estimate)) row.append(reserveLine(choice));
        box.addEventListener('change', () => { apply.disabled = !selected.some(item => item.checked); });
        preview.append(row);
      });
      if (choices.length === 1) preview.append(paragraph('Найден один состав. Текущий вариант Б сохранится.'));
      preview.append(apply);
    } catch (error) {
      if (at === generation) status.textContent = error.message;
    } finally {
      if (at === generation) calculate.disabled = false;
    }
  });
  openEditor('Подбор составов для этапа', form);
}

function variantEditor(i) {
  const current=workspace.variants[i];
  const form=node('form'), title=textField('Название варианта',current.name);
  const members=checks('Участники состава',workspace.people.map(p=>[p.id,p.name]),current.members);
  form.append(title.wrap,members.group,actions());
  form.addEventListener('submit',event=>{
    event.preventDefault(); if(!title.input.value.trim()){formError(form,'Укажите название варианта.');return;}
    current.name=title.input.value.trim();current.members=members.values();commit();
  });
  openEditor('Изменить состав',form);
}
const roleSources=['Самоопределение','Индивидуальный отчёт Belbin','Оценка с консультантом','Авторская самооценка','Учебный пример'];
const typeSources=['Самоопределение','Результат опросника','Заключение консультанта','Авторская самооценка','Учебный пример'];
function assessmentPanel(roleFields, typeField, roleSource, typeSource) {
  const panel=node('details',null,'form-section');
  panel.append(node('summary','Пройти авторскую самооценку'));
  panel.append(paragraph('Вспомните, как вы обычно работаете в проекте. Это ориентир для обсуждения ролей и социотипа. Официальный отчёт Belbin можно внести в профиль отдельно.'));
  const roleGroup=node('details');roleGroup.append(node('summary','Командные роли'),paragraph(catalog.role_rule));
  const scoreFields=new Map();
  for(const r of catalog.roles){
    const f=selectField(r.question,[['','Пропустить'],...catalog.role_scale.map((value, i)=>[String(i),i+' • '+value])],'');
    roleGroup.append(f.wrap); scoreFields.set(r.id,f.input);
  }
  const axisGroup=node('details');axisGroup.append(node('summary','Рабочие предпочтения'),paragraph(catalog.type_rule));
  const axisFields=new Map();
  for(const a of catalog.axes){
    const list=[];
    for(const q of a.questions){
      const f=selectField(q,[['','Пропустить'],['-1',a.left],['0','Зависит от ситуации'],['1',a.right]],'');
      axisGroup.append(f.wrap);list.push(f.input);
    }
    axisFields.set(a.id,list);
  }
  const preview=node('div',null,'assess-preview');preview.setAttribute('role','status');
  const calculate=btn('Посмотреть результат',async()=>{
    const role_scores={},axis_scores={};
    for(const [id,input] of scoreFields) if(input.value!=='') role_scores[id]=Number(input.value);
    for(const [id,inputs] of axisFields) axis_scores[id]=inputs.map(el=>el.value===''?null:Number(el.value));
    if(!Object.keys(role_scores).length&&!Object.values(axis_scores).some(a=>a.some(x=>x!==null))){preview.replaceChildren(paragraph('Ответьте хотя бы на один вопрос.'));return;}
    calculate.disabled=true;preview.replaceChildren(paragraph('Считаем по ответам…'));
    try {
      const data=await api('/api/assess',{role_scores,axis_scores});
      preview.replaceChildren();
      preview.append(paragraph('Предложенные роли: '+(formatRoles(data.roles)||'недостаточно данных')+'.'));
      const typeName=typeNames.get(data.type);
      preview.append(paragraph('Ориентир по социотипу: '+(typeName || 'тип не определён')+'.'));
      if(!typeName && data.candidates?.length && data.candidates.length<catalog.types.length) {
        preview.append(paragraph('Возможные варианты: '+data.candidates.map(id=>typeNames.get(id) || id).join(', ')+'.'));
      }
      if(data.roles.length || data.type){
        const apply=btn('Перенести предложенные результаты',()=>{
          if(data.roles.length){for(const item of roleFields.inputs)item.checked=data.roles.includes(item.value);roleSource.value='Авторская самооценка';}
          if(data.type){typeField.value=data.type;typeSource.value='Авторская самооценка';}
          panel.open=false;roleFields.group.scrollIntoView({block:'nearest'});
        });
        preview.append(paragraph('После переноса проверьте роли, которые готовы взять.'),apply);
      }
    } catch(err){preview.replaceChildren(paragraph(err.message));}
    finally{calculate.disabled=false;}
  });
  function invalidate(){preview.replaceChildren();}
  for(const input of [...scoreFields.values(),...Array.from(axisFields.values()).flat()])input.addEventListener('change',invalidate);
  panel.append(roleGroup,axisGroup,calculate,preview);return panel;
}
function personEditor(id) {
  const current=workspace.people.find(p=>p.id===id);
  const p=current || {name:'',roles:[],type:null,skills:[],available:null};
  const form=node('form');
  const name=textField('Имя или псевдоним',p.name,60);
  const roles=checks('Роли, которые участник готов взять',catalog.roles.map(r=>[r.id,r.label,r.description]),p.roles);
  const type=selectField('Социотип',[['','Не определён'],...catalog.types.map(t=>[t.id,t.label+' ('+t.code+')'])],p.type||'');
  const rs=selectField('Источник сведений о ролях',roleSources.map(s=>[s,s]),p.roleSource||roleSources[0]);
  const ts=selectField('Источник сведений о социотипе',typeSources.map(s=>[s,s]),p.typeSource||typeSources[0]);
  const date=textField('Дата оценки ролей',p.roleDate||'',10,false);
  const typeDate=textField('Дата определения социотипа',p.typeDate||'',10,false);
  date.input.type='date'; typeDate.input.type='date';
  const roleEvidence=node('div',null,'grid2');roleEvidence.append(rs.wrap,date.wrap);
  const typeEvidence=node('div',null,'grid2');typeEvidence.append(ts.wrap,typeDate.wrap);
  const able=selectField('Доступность на этапе',[['','Уточняется'],['yes','Доступен'],['no','Недоступен']],p.available===true?'yes':p.available===false?'no':'');
  const skills=textField('Навыки через запятую',p.skills.join(', '),350,false);
  const actionRow=actions();
  if(current){
    actionRow.prepend(btn('Удалить',()=>{
      if(!window.confirm('Удалить профиль «'+p.name+'» и убрать его из обоих составов?'))return;
      workspace.people=workspace.people.filter(x=>x.id!==id);
      for(const v of [...workspace.variants,...workspace.projects])v.members=v.members.filter(x=>x!==id);
      commit();
    },'link danger'));
  }
  form.append(name.wrap,assessmentPanel(roles,type.input,rs.input,ts.input),roles.group,roleEvidence,type.wrap,typeEvidence,able.wrap,skills.wrap,actionRow);
  form.addEventListener('submit',event=>{
    event.preventDefault();const label=name.input.value.trim();
    if(!label){formError(form,'Укажите имя или псевдоним.');return;}
    const record={id:current?.id||crypto.randomUUID(),name:label,roles:roles.values(),type:type.input.value||null,skills:splitSkills(skills.input.value),available:able.input.value===''?null:able.input.value==='yes',roleSource:rs.input.value,typeSource:ts.input.value,roleDate:date.input.value,typeDate:typeDate.input.value};
    if(current)workspace.people[workspace.people.indexOf(current)]=record;else workspace.people.push(record);
    commit();
  });
  openEditor(current?'Профиль участника':'Новый участник',form);
}
function avatar(person, small=false) {
  const el=node('span',null,'avatar'+(small?' small':''));
  const letters=person.name.trim().split(/\s+/).slice(0,2).map(n=>Array.from(n)[0]).join('').toLocaleUpperCase('ru');
  el.textContent=letters||'?';
  const color=Array.from(person.id).reduce((v,c)=>v+c.codePointAt(0),0)%6;
  el.dataset.color=String(color);
  el.setAttribute('aria-hidden','true');
  return el;
}
function renderPeople() {
  const container=byId('people'); container.replaceChildren();
  byId('nav-count').textContent=workspace.people.length;
  if(!workspace.people.length) container.append(paragraph('Добавьте первого участника, чтобы собрать команду.','empty'));
  for(const p of workspace.people) {
    const card=node('article',null,'person'), head=node('header',null,'person-top');
    const meta=node('div',null,'person-meta');
    const status=p.available===true?'Доступен':p.available===false?'Недоступен':'Доступность уточняется';
    meta.append(node('h3',p.name),node('span',status,'person-status'+(p.available===true?' available':'')));
    head.append(avatar(p),meta,btn('Изменить',()=>personEditor(p.id),'link'));
    card.append(head);
    const chips=node('div',null,'chips');
    for(const role of p.roles)chips.append(node('span',roleNames.get(role)||role,'chip'));
    card.append(chips,infoLine('Социотип',typeNames.get(p.type)||'Не определён'),
      infoLine('Навыки',p.skills.join(', ')||'Не указаны'));
    container.append(card);
  }
}
function reserveLine(record) {
  const details=node('details',null,'reserve');
  details.append(node('summary','Резерв покрытия: около '+Math.round(record.reserve_estimate*100)+'%'),
    paragraph('Сколько требований этапа, по оценке модели '+record.rank_model+', останется закрыто, если один человек выпадет из состава.','text-note'));
  return details;
}
function infoLine(title,value) {
  const row=node('p',null,'info-line');row.append(node('small',title),node('span',value));return row;
}
function projectEditor(id) {
  const record=workspace.projects.find(p=>p.id===id);
  const project=record||{name:'',required_roles:[],required_skills:[],members:[],capacity:null};
  const form=node('form'),title=textField('Название проекта',project.name);
  const roles=checks('Какие роли требуются',catalog.roles.map(r=>[r.id,r.label,r.description]),project.required_roles);
  const skills=textField('Нужные навыки через запятую',project.required_skills.join(', '),350,false);
  const members=checks('Кто уже участвует',workspace.people.map(p=>[p.id,p.name]),project.members);
  const size=textField('Всего мест в команде',project.capacity==null?'':String(project.capacity),2,false);
  size.input.type='number';size.input.min='1';size.input.max='48';size.input.placeholder='Без ограничения';
  const controls=actions();
  if(record)controls.prepend(btn('Удалить',()=>{
    if(!window.confirm('Удалить проект «'+project.name+'»?'))return;
    workspace.projects=workspace.projects.filter(p=>p.id!==id);commit();
  },'link danger'));
  form.append(title.wrap,roles.group,skills.wrap,members.group,size.wrap,controls);
  form.addEventListener('submit',event=>{
    event.preventDefault();
    const name=title.input.value.trim(),capacity=size.input.value?Number(size.input.value):null;
    if(!name){formError(form,'Укажите название проекта.');return;}
    if(capacity!=null && capacity<members.values().length){formError(form,'Число мест должно вмещать текущих участников.');return;}
    const data={id:record?.id||crypto.randomUUID(),name,required_roles:roles.values(),required_skills:splitSkills(skills.input.value),members:members.values(),capacity};
    if(record)workspace.projects[workspace.projects.indexOf(record)]=data;else workspace.projects.push(data);
    commit();
  });
  openEditor(record?'Настройка проекта':'Новый проект',form);
}
function renderProjects() {
  ++matchGeneration;
  const old=byId('candidate')?.value;
  const selected=workspace.people.find(p=>p.id===old) || workspace.people.find(p=>p.id==='ivan') || workspace.people[0];
  const field=selectField('Профиль участника',workspace.people.map(p=>[p.id,p.name]),selected?.id||'');
  field.input.id='candidate';field.input.disabled=!workspace.people.length;
  field.input.addEventListener('change',()=>{++matchGeneration;byId('match-results').replaceChildren();byId('match-button').disabled=false;});
  byId('match-profile').replaceChildren(field.wrap);
  byId('match-results').replaceChildren();
  byId('match-button').disabled=!workspace.people.length || !workspace.projects.length;
  const list=byId('projects');list.replaceChildren();
  for(const p of workspace.projects) {
    const card=node('article',null,'person project-card'),head=node('div',null,'person-top');
    head.append(node('h3',p.name),btn('Изменить',()=>projectEditor(p.id),'link'));
    card.append(head,infoLine('Состав',formatPeople(p.members)||'Пока не набран'),
      infoLine('Роли',formatRoles(p.required_roles)||'Не указаны'),infoLine('Навыки',p.required_skills.join(', ')||'Не указаны'),
      infoLine('Свободные места',p.capacity==null?'Без ограничения':String(Math.max(0,p.capacity-p.members.length))));
    list.append(card);
  }
  if(!workspace.projects.length)list.append(paragraph('Добавьте проект, его роли и текущих участников.','empty'));
  if(!workspace.people.length)byId('match-results').append(paragraph('Добавьте профиль в разделе «Участники».','empty'));
}
async function matchProjects() {
  const container=byId('match-results'),control=byId('match-button'),person=byId('candidate').value;
  const serial=++matchGeneration;
  control.disabled=true;container.replaceChildren(paragraph('Сопоставляем профиль с открытыми ролями…','empty'));
  try{
    const result=await api('/api/projects/match',{person_id:person,members:workspace.people,projects:workspace.projects});
    if(serial!==matchGeneration)return;
    container.replaceChildren();
    if(!result.matches.length){
      const panel=node('div',null,'empty');panel.append(node('strong','Подходящих проектов пока нет.'));
      const {already_member,full,no_open_role}=result.excluded||{};
      const reasons=[];
      if(already_member)reasons.push('Уже в составе: '+already_member);if(full)reasons.push('Все места заняты: '+full);
      if(no_open_role)reasons.push('Нет совпадающих открытых задач: '+no_open_role);
      panel.append(paragraph(reasons.join('. ')||'Проверьте доступность участника и требования проектов.'));
      container.append(panel);return;
    }
    container.append(node('h2','Подходящие проекты','section-title'));
    for(const match of result.matches){
      const project=workspace.projects.find(p=>p.id===match.id);
      const card=node('article',null,'match-card'),head=node('div',null,'split');
      head.append(node('h3',match.name),btn('Сравнить с участником',()=>{
        if(!project)return;
        workspace.stage=project.name;workspace.required_roles=[...project.required_roles];workspace.required_skills=[...project.required_skills];
        workspace.variants=[{name:'Текущий состав',members:[...project.members]},
          {name:'Новый состав',members:[...project.members,person]}];
        detailView='roles';save();refresh();navigate('compare');
      },'btn'));
      card.append(head);
      if(match.added_roles.length)card.append(infoLine('Закроет роли',formatRoles(match.added_roles)));
      if(match.added_skills.length)card.append(infoLine('Добавит навыки',match.added_skills.join(', ')));
      if(Number.isFinite(match.reserve_estimate))card.append(reserveLine(match));
      if(match.question){const box=node('div',null,'discussion');box.append(node('h4','Вопрос для команды'),paragraph(match.question,'wrap'),paragraph('Подобрала встроенная модель '+match.question_model,'text-note'));card.append(box);}
      if(match.pairs?.length)card.append(pairSection(match.pairs));
      container.append(card);
    }
  }catch(error){if(serial===matchGeneration)container.replaceChildren(paragraph(error.message,'form-error'));}
  finally{if(serial===matchGeneration)control.disabled=false;}
}
function updateModelIndicator(){
  const button=byId('model-settings');
  button.dataset.state=modelInfo?.available && modelInfo.models.length?'ready':modelInfo?'offline':'unknown';
  button.title=modelInfo?.available?'Установлено локальных моделей: '+modelInfo.models.length:'Настройки локальной языковой модели';
}
async function loadModels() {
  const call=++modelRequest;
  let info;
  try{info=await api('/api/models');if(!Array.isArray(info.models))throw new Error('Список моделей недоступен.');}
  catch(error){info={available:false,models:[],default_model:'',note:error.message};}
  if(call===modelRequest){modelInfo=info;updateModelIndicator();}
  return info;
}
function modelEditor() {
  const form=node('form'),status=paragraph('Проверяем локальный Ollama…','model-info'),fields=node('div');
  status.setAttribute('role','status');
  const reload=btn('Обновить список',read);
  const saveButton=node('button','Сохранить','btn primary');saveButton.type='submit';saveButton.disabled=true;
  const controls=node('div',null,'buttons'); controls.append(reload,saveButton);
  const hint=node('details',null,'instruction');hint.append(node('summary','Как добавить модель'));
  const link=sourceLink('Установите Ollama','https://ollama.com/download');
  const install=paragraph('');install.append(link,' и запустите приложение. В терминале загрузите модель, затем обновите список.');hint.append(install,node('code','ollama pull qwen3.5:4b'));
  form.append(paragraph('Встроенная сеть ранжирует вопросы. Локальная языковая модель может сформулировать вопрос по данным состава.','thin'),status,fields,hint,controls);
  let select,visit=0;
  async function read(){
    const now=++visit;reload.disabled=true;saveButton.disabled=true;status.textContent='Проверяем локальный Ollama…';
    const info=await loadModels();if(now!==visit || !form.isConnected)return;
    status.textContent=info.available ? (info.models.length?'Ollama отвечает. Установлено моделей: '+info.models.length+'.':'Ollama отвечает. Локальные модели ещё не установлены.') : 'Список Ollama недоступен. '+(info.note||'Запустите Ollama и обновите список.');
    const choices=[['','Автоматически'+(info.default_model?' ('+info.default_model+')':'')],...info.models.map(m=>[m,m])];
    if(selectedModel && !info.models.includes(selectedModel))choices.push([selectedModel,selectedModel+' (не найдена)']);
    select=selectField('Языковая модель',choices,selectedModel);fields.replaceChildren(select.wrap);saveButton.disabled=false;reload.disabled=false;
  }
  form.addEventListener('submit',event=>{
    event.preventDefault();if(!select)return;
    const value=select.input.value;
    if(selectedModel!==value){
      selectedModel=value;
      try{localStorage.setItem(modelKey,value);}catch{toast('Выбор модели сохранён только на время этой вкладки.');}
      refresh();
    }
    editor.close();
  });
  openEditor('Локальные модели',form);read();
}

function requestFor(i) {
  const ids=workspace.variants[i].members;
  return {required_roles:workspace.required_roles,required_skills:workspace.required_skills,members:ids.map(id=>workspace.people.find(p=>p.id===id))};
}
function component(title, cls='block') {
  const section=node('section',null,cls);section.append(node('h3',title));return section;
}
function sourceLink(title,url){
  const el=node('a',title);
  el.href=url;el.rel='noreferrer noopener';el.target='_blank';return el;
}
function pairSection(pairs) {
  const section=component('Рабочие отношения участников');
  if(!pairs.length){section.append(paragraph('Для анализа рабочих отношений требуются профили как минимум двух участников.'));return section;}
  for(const pair of pairs){
    const details=node('details'),left=personName(pair.left),right=personName(pair.right);
    const summary=node('summary');
    const signals={possible:'Проверить по опыту',discuss:'Нужно обсудить',unknown:'Мало данных',complement:'Взаимодополнение'};
    summary.append(node('span',left+' и '+right));
    if(signals[pair.signal]) summary.append(node('small',signals[pair.signal],'pair-tag '+pair.signal));
    details.append(summary);
    const body=node('div',null,'pair-body');
    if(pair.relation){
      const directional=pair.reverse_relation!==pair.relation;
      const text=directional?left+' → '+right+': '+pair.relation+'. '+right+' → '+left+': '+pair.reverse_relation+'.':'По справочнику: '+pair.relation+'.';
      body.append(paragraph(text,'wrap'));
    }else body.append(paragraph('Тип одного или обоих участников не определён. Соционическое описание недоступно.','wrap'));
    if(pair.strength)body.append(paragraph(pair.strength,'wrap'));
    if(pair.risk)body.append(paragraph(pair.risk,'wrap'));
    body.append(paragraph('Общие роли: '+(formatRoles(pair.shared_roles)||'нет совпадений')+'.','wrap'));
    if(pair.complementary_roles.length)body.append(paragraph('Разные роли: '+formatRoles(pair.complementary_roles)+'.','wrap'));
    body.append(paragraph(pair.question,'wrap'));details.append(body);section.append(details);
  }
  const ref=node('p',null,'text-note');ref.append('Справочная модель взаимодействия. ',sourceLink('Таблица отношений',catalog.sources.relations));section.append(ref);
  return section;
}
function insightSection(i) {
  const section=component('Подготовка к обсуждению','block explain');
  const task=explanations.get(i);
  if(!task){
    const generate=btn('Подготовить вопрос',async()=>{
      const snapshot=revision;
      explanations.set(i,{pending:true});section.replaceWith(insightSection(i));
      try {
        const report=await api('/api/explain',{...requestFor(i),...(selectedModel?{model:selectedModel}:{})});
        if(snapshot!==revision)return;
        explanations.set(i,{report});
      }catch(err){
        if(snapshot!==revision)return;
        explanations.set(i,{error:err.message});
      }
      const old=document.querySelector('#variant-'+i+' .explain');
      if(old)old.replaceWith(insightSection(i));
    },'btn explain-button');
    section.append(paragraph('Вопрос для рабочей встречи составляется с учётом незакрытых ролей, навыков и доступности участников.','text-note'),
      paragraph(selectedModel?'Выбрана модель Ollama: '+selectedModel:'Языковая модель выбирается автоматически.','model-source'),generate);return section;
  }
  if(task.pending){
    const msg=paragraph('Готовим разбор на этом компьютере. Первый запуск может занять около минуты.');msg.setAttribute('role','status');section.append(msg);return section;
  }
  if(task.error){
    section.append(paragraph(task.error),btn('Попробовать ещё раз',()=>{explanations.delete(i);section.replaceWith(insightSection(i));}));return section;
  }
  const report=task.report;
  section.append(paragraph(report.summary,'expl-text wrap'));
  if(report.discussion?.question){
    const frame=node('div',null,'discussion');
    frame.append(node('h4','Вопрос для команды'),paragraph(report.discussion.question,'wrap'));
    const kind=report.discussion.mode==='generated'?'Вопрос сформировала модель ':'Вопрос подобрала модель ';
    frame.append(paragraph(kind+report.discussion.model+'.','text-note'));
    if(report.discussion.note)frame.append(paragraph(report.discussion.note,'text-note'));
    section.append(frame);
  }
  const details=node('details');details.append(node('summary','Основания разбора'));
  const list=node('ul',null,'insight-list');
  for(const insight of report.insights||[]){
    const item=node('li',null,'expl-text wrap');item.append(node('strong',insight.title),paragraph(insight.text,'wrap'));
    if(insight.evidence)item.append(paragraph('Основание: '+insight.evidence,'text-note'));
    if(insight.question)item.append(paragraph(insight.question,'text-note'));list.append(item);
  }
  details.append(list);
  if(report.limitation)details.append(paragraph(report.limitation,'text-note'));
  if(report.model)details.append(paragraph('Модель ранжирования: '+report.model+'.','text-note'));
  section.append(details,btn('Повторить разбор',()=>{explanations.delete(i);section.replaceWith(insightSection(i));},'link'));return section;
}
function editComposition(index) {
  const name = workspace.variants[index].name;
  const edit = btn('Изменить', () => variantEditor(index), 'link');
  edit.setAttribute('aria-label', 'Изменить состав «' + name + '»');
  return edit;
}

function compositionHeading(index) {
  const variant = workspace.variants[index];
  const wrapper = node('div', null, 'composition-heading');
  wrapper.append(node('strong', variant.name));
  if (detailView === 'pairs') wrapper.append(editComposition(index));
  return wrapper;
}

function comparisonTable(title, results) {
  const table = node('table', null, 'worksheet');
  table.append(node('caption', title));
  const header = table.createTHead().insertRow();
  const criterion = node('th', 'Показатель');
  criterion.scope = 'col';
  header.append(criterion);
  results.forEach((result, index) => {
    const heading = node('th');
    heading.scope = 'col';
    heading.append(compositionHeading(index));
    header.append(heading);
  });
  return table;
}

function addWorksheetRow(body, label, values, description) {
  const tr = body.insertRow();
  const header = node('th', label);
  header.scope = 'row';
  if (description) header.append(node('small', description));
  tr.append(header);
  for (const value of values) {
    const cell = tr.insertCell();
    if (typeof value === 'string') cell.textContent = value;
    else cell.append(value);
  }
}

function absence(label) {
  return node('span', label, 'unassigned');
}

function addGroup(table, title) {
  const body = table.createTBody();
  const head = node('th', title);
  head.colSpan = 3;
  head.scope = 'rowgroup';
  body.insertRow().append(head);
  return body;
}

function availabilityText(data) {
  const missing = data.availability.unavailable;
  const pending = data.availability.unknown;
  const records = [data.availability.available.length + ' из ' + data.members.length];
  if (missing.length) records.push('Недоступны: ' + formatPeople(missing));
  if (pending.length) records.push('Ожидается подтверждение: ' + formatPeople(pending));
  return records.join('. ');
}

function rolesWorksheet(results) {
  const table = comparisonTable('Распределение командных ролей', results);
  const body = table.createTBody();
  addWorksheetRow(body, 'Участники', results.map(data => formatPeople(data.members.map(p => p.id)) || 'Состав не определён'));
  addWorksheetRow(body, 'Доступны на этапе', results.map(availabilityText));
  const roles = addGroup(table, 'Поведенческие роли по методике Р. Белбина');
  if (!workspace.required_roles.length) {
    addWorksheetRow(roles, 'Требуемые роли', results.map(() => 'Укажите в условиях этапа'));
  }
  for (const role of workspace.required_roles) {
    const description = catalog.roles.find(record => record.id === role)?.description;
    const assignments = results.map(data => {
      const people = data.assignments[role];
      if (people.length) return formatPeople(people);
      const possible = data.possible_assignments[role];
      return absence(possible.length ? 'Уточнить доступность: ' + formatPeople(possible) : 'Роль свободна');
    });
    addWorksheetRow(roles, roleNames.get(role) || role, assignments, description);
  }
  if (workspace.required_skills.length) {
    const skills = addGroup(table, 'Профессиональные навыки');
    for (const skill of workspace.required_skills) {
      addWorksheetRow(skills, skill, results.map(data => {
        const names = formatPeople(data.skills.assignments[skill] || []);
        return names || absence('Навык не подтверждён');
      }));
    }
  }
  const balance = addGroup(table, 'Баланс состава');
  addWorksheetRow(balance, 'Обеспеченность ролями', results.map(data => data.coverage.total
    ? data.coverage.covered + ' из ' + data.coverage.total : 'Роли не заданы'));
  addWorksheetRow(balance, 'Роли без подмены', results.map(data => formatRoles(data.team_review.role_balance.single_owner) || 'Нет'));
  addWorksheetRow(balance, 'Роли с подменой', results.map(data => formatRoles(data.team_review.role_balance.backed_up) || 'Нет'));
  return table;
}

function teamCommunication(results) {
  const table = comparisonTable('Условия взаимодействия в команде', results);
  const body = table.createTBody();
  addWorksheetRow(body, 'Социотипы участников', results.map(data => {
    if (!data.members.length) return 'Состав не определён';
    const list = node('ul', null, 'type-list');
    for (const person of data.members) {
      const item = node('li');
      item.append(node('strong', personName(person.id)), node('span', typeNames.get(person.type) || 'Тип не указан'));
      list.append(item);
    }
    return list;
  }));
  const group = addGroup(table, 'Сочетания социотипов внутри состава');
  addWorksheetRow(group, 'Связи с известными типами', results.map(data => {
    const info = data.team_review.communication;
    return info.total ? info.known + ' из ' + info.total : 'Меньше двух участников';
  }));
  addWorksheetRow(group, 'Дуальные отношения', results.map(data => String(data.team_review.communication.complement)), 'Справочная модель предполагает взаимное дополнение.');
  addWorksheetRow(group, 'Требуют обсуждения', results.map(data => String(data.team_review.communication.discuss)), 'Отношения конфликта или ревизии по справочной таблице.');
  addWorksheetRow(group, 'Другие известные отношения', results.map(data => String(data.team_review.communication.other)));
  addWorksheetRow(group, 'Недостаточно данных', results.map(data => String(data.team_review.communication.unknown)));
  return table;
}

function peopleStack(ids) {
  const row=node('div',null,'avatar-stack');
  for(const id of ids.slice(0,4)) {
    const p=workspace.people.find(person=>person.id===id); if(p)row.append(avatar(p,true));
  }
  if(ids.length>4)row.append(node('span','+'+(ids.length-4),'stack-more'));
  return row;
}

function coverageMetric(label, covered, total) {
  const metric = node('div', null, 'metric');
  const numbers = node('div', null, 'metric-numbers');
  const track = node('div', null, 'track');
  track.setAttribute('aria-hidden', 'true');
  if (total) {
    numbers.append(node('strong', String(covered)), node('span', 'из ' + total));
    const fill = node('i');
    fill.style.width = (100 * covered / total) + '%';
    track.append(fill);
  } else {
    numbers.append(node('span', 'Не заданы'));
  }
  metric.append(node('small', label), numbers, track);
  return metric;
}

function compositionCards(results) {
  const group = node('div', null, 'variants');
  results.forEach((data, index) => {
    const variant = workspace.variants[index];
    const card = node('article', null, 'card');
    const header = node('header', null, 'variant-head');
    const title = node('div', null, 'split');
    title.append(node('h2', variant.name), editComposition(index));
    const roster = node('div', null, 'roster-line');
    roster.append(peopleStack(variant.members), paragraph(formatPeople(variant.members) || 'Участники не выбраны', 'names'));
    header.append(title, roster);
    const skills = Object.values(data.skills.assignments);
    const metrics = node('div', null, 'metrics');
    metrics.append(coverageMetric('Командные роли', data.coverage.covered, data.coverage.total),
      coverageMetric('Навыки этапа', skills.filter(people => people.length).length, skills.length));
    card.append(header, metrics);
    group.append(card);
  });
  return group;
}

function memberPanels(results, variantContent) {
  const panels = node('div', null, 'variant-panels');
  results.forEach((data, index) => {
    const panel = node('article', null, 'detail-panel');
    panel.id = 'variant-' + index;
    panel.append(node('h2', workspace.variants[index].name),
      paragraph(formatPeople(data.members.map(p => p.id)) || 'Состав не определён', 'roster'),
      variantContent(data, index));
    panels.append(panel);
  });
  return panels;
}

function renderCards() {
  for (const tab of byId('detail-tabs').querySelectorAll('button')) {
    tab.setAttribute('aria-pressed', String(tab.dataset.detail === detailView));
  }
  const loaded = workspace.variants.map((_, i) => analyses.get(i));
  const error = loaded.find(item => item?.error);
  if (error) {
    variants.setAttribute('aria-busy', 'false');
    variants.replaceChildren(paragraph(error.error, 'form-error'), btn('Повторить расчёт', refresh));
    return;
  }
  if (loaded.some(item => !item?.data)) {
    variants.setAttribute('aria-busy', 'true');
    variants.replaceChildren(paragraph('Идёт расчёт по профилям команды…'));
    return;
  }
  variants.setAttribute('aria-busy', 'false');
  const results = loaded.map(item => item.data);
  if (detailView === 'roles') {
    variants.replaceChildren(compositionCards(results), rolesWorksheet(results), paragraph('При распределении ролей и навыков учитываются участники, подтвердившие доступность на текущем этапе.', 'table-note'));
  } else if (detailView === 'pairs') {
    variants.replaceChildren(teamCommunication(results),
      paragraph('Учтены все участники выбранного состава. Соционическое описание служит основанием для обсуждения распределения задач и порядка согласования решений.', 'table-note'),
      memberPanels(results, data => pairSection(data.pairs)));
  } else {
    variants.replaceChildren(memberPanels(results, (_, index) => insightSection(index)));
  }
}

function stageMap() {
  const graph=byId('stage-graph');graph.replaceChildren();
  const available=workspace.people.filter(p=>p.available===true);
  const shown=available.slice(0,3);
  const orb=node('div',null,'orbital-field');orb.setAttribute('aria-hidden','true');
  for(let n=0;n<3;n++)orb.append(node('i'));
  graph.append(orb);
  const slots=shown.length===1?[1]:shown.length===2?[0,2]:[0,1,2];
  shown.forEach((p,i)=>{
    const n=btn('',()=>personEditor(p.id),'map-node spot-'+slots[i]);n.setAttribute('aria-label','Открыть профиль: '+p.name);
    n.append(avatar(p),node('span',p.name,'map-name'));graph.append(n);
  });
  const caption = available.length ? 'Доступны: ' + available.length : 'Доступных пока нет';
  graph.append(node('p', caption, 'map-caption'));
}

async function refresh() {
  const version = ++revision;
  explanations.clear();
  analyses.clear();
  byId('stage-title').textContent = workspace.stage;
  byId('demo-label').hidden = !workspace.example;
  byId('stage-facts').replaceChildren(
    node('span', 'Требуемых ролей: ' + workspace.required_roles.length),
    node('span', 'Навыков: ' + workspace.required_skills.length)
  );
  stageMap();
  renderCards();
  await Promise.all(workspace.variants.map(async (_, index) => {
    let result;
    try {
      result = {data: await api('/api/analyze', requestFor(index))};
    } catch (error) {
      result = {error: error.message};
    }
    if (revision === version) analyses.set(index, result);
  }));
  if (revision === version) renderCards();
}
async function launch(){
  try{
    catalog=await api('/api/catalog');
    roleNames=new Map(catalog.roles.map(x=>[x.id,x.label]));typeNames=new Map(catalog.types.map(x=>[x.id,x.label]));
    workspace=demo();
    try{const saved=localStorage.getItem(storageKey);if(saved){workspace=parseSaved(saved);byId('storage-status').textContent='Сохранено в браузере';}selectedModel=localStorage.getItem(modelKey)||'';}
    catch{toast('Сохранённые данные прочитать не удалось. Открыт учебный пример.');}
    for(const view of sections)byId('nav-'+view).onclick=()=>navigate(view);
    window.addEventListener('hashchange',()=>showView(location.hash.slice(1)));
    byId('stage-edit').onclick=stageEditor;byId('suggest').onclick=suggestionEditor;byId('add-person').onclick=()=>personEditor(null);
    byId('add-project').onclick=()=>projectEditor(null);byId('match-button').onclick=matchProjects;
    byId('model-settings').onclick=modelEditor;byId('dialog-close').onclick=()=>editor.close();
    for(const tab of byId('detail-tabs').querySelectorAll('button'))tab.onclick=()=>{detailView=tab.dataset.detail;renderCards();};
    renderPeople();renderProjects();showView(location.hash.slice(1));loadModels();await refresh();
  }catch(err){toast('Не удалось открыть модуль. Запустите локальный сервер и обновите страницу. '+err.message);}
}
launch();
