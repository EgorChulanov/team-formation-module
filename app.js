'use strict';

const byId = (id) => document.getElementById(id);
const variants = byId('variants');
const editor = byId('editor');
const dialogBody = byId('dialog-body');
const storageKey = 'project-team-module:workspace:v1';
let catalog, workspace;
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
    schema:1, example:true, stage:'Разработка прототипа', required_roles:['plant','monitor','implementer'], required_skills:['Прототипирование'],
    people:[
      {id:'olga',name:'Ольга',roles:['plant'],type:'ILE',skills:['Интервью'],available:true},
      {id:'ivan',name:'Иван',roles:['implementer'],type:'SEI',skills:['Прототипирование'],available:true},
      {id:'vera',name:'Вера',roles:['monitor'],type:'ESI',skills:['Прототипирование'],available:true}
    ].map(p=>({...p,roleSource:'Учебный пример',typeSource:'Учебный пример'})),
    variants:[{name:'Ольга и Иван',members:['olga','ivan']},{name:'Ольга и Вера',members:['olga','vera']}]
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
  return s;
}
function save() {
  workspace.example = false;
  try { localStorage.setItem(storageKey, JSON.stringify(workspace)); storageAvailable = true; }
  catch { storageAvailable = false; toast('Изменения доступны до закрытия вкладки. Браузер заблокировал локальное сохранение.'); }
  byId('storage-status').textContent = storageAvailable ? 'Сохранено в браузере' : 'Только в этой вкладке';
}
function commit() {
  save(); editor.close(); renderPeople(); refresh();
}
function showView(key) {
  const compare = key === 'compare';
  byId('compare-view').hidden = !compare; byId('people-view').hidden = compare;
  for (const [id, active] of [['nav-compare',compare],['nav-people',!compare]]) {
    if (active) byId(id).setAttribute('aria-current','page');
    else byId(id).removeAttribute('aria-current');
  }
  document.title = (compare ? 'Сравнение составов' : 'Участники') + ' | Состав команды';
  window.scrollTo(0,0);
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
  openEditor('Настройка этапа',form);
}
function suggestionEditor() {
  const form = node('form');
  const size = textField('Число участников в одном составе', '', 2);
  size.input.type = 'number';
  size.input.min = '1';
  size.input.max = String(Math.min(48, Math.max(1, workspace.people.length)));
  const available = workspace.people.filter(p => p.available === true).length;
  size.input.value = String(Math.min(Math.max(1, available), Math.max(2, workspace.variants[0].members.length)));
  const status = paragraph('', 'text-note');
  status.setAttribute('role', 'status');
  const preview = node('div', null, 'preview-list');
  const calculate = node('button', 'Найти варианты', 'btn primary');
  calculate.type = 'submit';
  const controls = node('div', null, 'buttons');
  controls.append(btn('Отмена', () => editor.close()), calculate);
  form.append(paragraph('Модуль ищет доступных участников с нужными ролями и навыками. Сначала выберите размер команды, затем отметьте результаты для сравнения.'),
    size.wrap, controls, status, preview);
  let generation = 0;
  size.input.addEventListener('input', () => {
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
        size: Number(size.input.value)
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
      for(const v of workspace.variants)v.members=v.members.filter(x=>x!==id);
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
function renderPeople() {
  const container=byId('people');container.replaceChildren();byId('nav-count').textContent=workspace.people.length;
  if(!workspace.people.length)container.append(paragraph('Добавьте первого участника, чтобы собрать команду.','empty'));
  for(const p of workspace.people){
    const card=node('article',null,'person'),head=node('div',null,'person-top'),chips=node('div',null,'chips');
    head.append(node('h3',p.name),btn('Изменить',()=>personEditor(p.id),'link'));
    for(const role of p.roles)chips.append(node('span',roleNames.get(role)||role,'chip'));
    if(!p.roles.length)chips.append(paragraph('Роли ещё не подтверждены.'));
    card.append(head,chips,paragraph('Социотип: '+(typeNames.get(p.type)||'не определён')+'. '+(p.available===null?'Доступность уточняется':p.available?'Доступен на этапе':'Недоступен на этапе')+'.'));
    if(p.skills.length)card.append(paragraph('Навыки: '+p.skills.join(', ')+'.'));
    container.append(card);
  }
}
function requestFor(i) {
  const ids=workspace.variants[i].members;
  return {required_roles:workspace.required_roles,required_skills:workspace.required_skills,members:ids.map(id=>workspace.people.find(p=>p.id===id))};
}
function component(title, cls='block') {
  const section=node('section',null,cls);section.append(node('h3',title));return section;
}
function dataRow(left,right,missing) {
  const row=node('li',null,missing?'gap':'');row.append(node('span',left),node('span',right));return row;
}
function sourceLink(title,url){
  const el=node('a',title);
  el.href=url;el.rel='noreferrer noopener';el.target='_blank';return el;
}
function pairSection(pairs) {
  const section=component('Взаимодействие пар');
  if(!pairs.length){section.append(paragraph('Карточки появятся, когда в составе будет минимум два человека.'));return section;}
  for(const pair of pairs){
    const details=node('details'),left=personName(pair.left),right=personName(pair.right);
    details.append(node('summary',left+' и '+right));
    const body=node('div',null,'pair-body');
    if(pair.relation){
      const directional=pair.reverse_relation!==pair.relation;
      const text=directional?left+' → '+right+': '+pair.relation+'. '+right+' → '+left+': '+pair.reverse_relation+'.':'По справочнику: '+pair.relation+'.';
      body.append(paragraph(text,'wrap'));
    }else body.append(paragraph('Тип одного или обоих участников не определён. Соционическое описание недоступно.','wrap'));
    body.append(paragraph('Общие роли: '+(formatRoles(pair.shared_roles)||'нет совпадений')+'.','wrap'));
    if(pair.complementary_roles.length)body.append(paragraph('Разные роли: '+formatRoles(pair.complementary_roles)+'.','wrap'));
    body.append(paragraph('Обсудите: '+pair.question,'wrap'));details.append(body);section.append(details);
  }
  const ref=node('p',null,'text-note');ref.append('Справочная модель взаимодействия. ',sourceLink('Таблица отношений',catalog.sources.relations));section.append(ref);
  return section;
}
function insightSection(i) {
  const section=component('Нейросетевой разбор','block explain');
  const task=explanations.get(i);
  if(!task){
    const generate=btn('Разобрать этот состав',async()=>{
      const snapshot=revision;
      explanations.set(i,{pending:true});section.replaceWith(insightSection(i));
      try {
        const report=await api('/api/explain',requestFor(i));
        if(snapshot!==revision)return;
        explanations.set(i,{report});
      }catch(err){
        if(snapshot!==revision)return;
        explanations.set(i,{error:err.message});
      }
      const old=document.querySelector('#variant-'+i+' .explain');
      if(old)old.replaceWith(insightSection(i));
    },'btn explain-button');
    section.append(paragraph('Встроенная нейросеть выберет, что обсудить первым. Если подключена языковая модель, она сформулирует вопрос по данным этого состава.','text-note'), generate);return section;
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
  section.append(details);return section;
}
function cardFor(i,data,error) {
  const v=workspace.variants[i],card=node('article',null,'card');card.id='variant-'+i;
  const head=node('header',null,'variant-head'),split=node('div',null,'split'),title=node('h2',v.name);
  title.id='variant-title-'+i;card.setAttribute('aria-labelledby',title.id);
  head.append(node('span',i===0?'Вариант А':'Вариант Б','variant-label'));
  split.append(title,btn('Изменить',()=>variantEditor(i),'link'));head.append(split,paragraph(formatPeople(v.members)||'Участники ещё не выбраны','names'));card.append(head);
  if(error){card.append(paragraph(error,'form-error'),btn('Повторить расчёт',refresh));return card;}
  if(!data){card.append(paragraph('Считаем покрытие ролей…','block thin'));return card;}
  const metric=node('div',null,'metric'),inner=node('div',null,'metric-main');
  inner.append(node('strong',data.coverage.covered+' / '+data.coverage.total),node('span','ролей закрыто'));metric.append(inner);
  const track=node('div',null,'track'),fill=node('i');fill.style.width=(data.coverage.percent || 0)+'%';track.append(fill);track.setAttribute('aria-hidden','true');metric.append(track);card.append(metric);
  const roles=component('Распределение ролей'),rows=node('ul',null,'rows');
  if(!data.required_roles.length)roles.append(paragraph('Укажите роли в настройках этапа.'));
  for(const id of data.required_roles){
    const assigned=data.assignments[id],possible=data.possible_assignments[id];
    const label=assigned.length?formatPeople(assigned):possible.length?'Уточнить: '+formatPeople(possible):'Нет исполнителя';
    rows.append(dataRow(roleNames.get(id),label,!assigned.length));
  }
  roles.append(rows);
  if(data.availability.unknown.length)roles.append(paragraph('Доступность уточняется: '+formatPeople(data.availability.unknown)+'.'));
  if(data.availability.unavailable.length)roles.append(paragraph('Недоступны: '+formatPeople(data.availability.unavailable)+'.'));
  card.append(roles);
  if(Object.keys(data.skills.assignments).length){
    const skills=component('Навыки этапа'),list=node('ul',null,'rows');
    for(const [skill,ids] of Object.entries(data.skills.assignments))list.append(dataRow(skill,ids.length?formatPeople(ids):'Уточнить навык',!ids.length));
    skills.append(list);card.append(skills);
  }
  card.append(pairSection(data.pairs),insightSection(i));return card;
}
async function refresh(){
  const version=++revision;explanations.clear();
  byId('stage-title').textContent=workspace.stage;
  const facts=byId('stage-facts');facts.replaceChildren(paragraph('Ролей на этапе: '+workspace.required_roles.length+'  /  Обязательных навыков: '+workspace.required_skills.length,'stage-fact'));
  if(workspace.example)facts.append(paragraph('Учебный пример. Измените роли этапа или составы.','stage-details'));
  variants.replaceChildren(cardFor(0),cardFor(1));
  await Promise.all(workspace.variants.map(async(_,i)=>{
    let data,error;
    try{data=await api('/api/analyze',requestFor(i));}
    catch(err){error=err.message;}
    if(revision!==version)return;
    byId('variant-'+i).replaceWith(cardFor(i,data,error));
  }));
}
async function launch(){
  try{
    catalog=await api('/api/catalog');
    roleNames=new Map(catalog.roles.map(x=>[x.id,x.label]));typeNames=new Map(catalog.types.map(x=>[x.id,x.label]));
    workspace=demo();
    try{const saved=localStorage.getItem(storageKey);if(saved)workspace=parseSaved(saved);}
    catch{toast('Сохранённые данные прочитать не удалось. Открыт учебный пример.');}
    byId('nav-compare').onclick=()=>showView('compare');byId('nav-people').onclick=()=>showView('people');
    byId('stage-edit').onclick=stageEditor;byId('suggest').onclick=suggestionEditor;byId('add-person').onclick=()=>personEditor(null);
    byId('dialog-close').onclick=()=>editor.close();
    renderPeople();await refresh();
  }catch(err){toast('Не удалось открыть модуль. Запустите локальный сервер и обновите страницу. '+err.message);}
}
launch();
