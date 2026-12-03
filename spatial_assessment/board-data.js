(function (root) {
'use strict';

function createCloud(settings, storage) {
  if (!root.WorkBuddyCloud || !settings.endpoint || !settings.publishableKey) return null;
  const {endpoint, oauthRelayBaseUrl, publishableKey} = settings;
  return root.WorkBuddyCloud.createWorkBuddyCloud({endpoint, oauthRelayBaseUrl, publishableKey, storage});
}

async function fetchResults(cloud, {part, columns = '*', signal} = {}) {
  const pageSize = 1000;
  const rows = [];
  for (let offset = 0; ; offset += pageSize) {
    signal?.throwIfAborted();
    let query = cloud.database.from('results').select(columns);
    if (part) query = query.eq('part', part);
    const {data, error} = await query.order('created_at', {ascending: false})
      .order('id', {ascending: false}).range(offset, offset + pageSize - 1);
    signal?.throwIfAborted();
    if (error) throw error;
    if (!Array.isArray(data)) throw new Error('成绩数据格式有误');
    rows.push(...data);
    if (data.length < pageSize) return rows;
  }
}

var COLLEGE_RULES = [
  { name:'机械工程学院',       re:/机械|卓机|机自|车辆/ },
  { name:'环境科学与工程学院', re:/环境|新能源|能环|建环/ },
  { name:'材料科学与工程学院', re:/材料|高分子|卓高|功能材料/ },
  { name:'土木工程学院',       re:/土木|土门|建工/ },
  { name:'生物科学与技术学院', re:/生物|生医/ },
  { name:'服装与艺术设计学院', re:/服工|服装|服设/ },
  { name:'经济管理学院',       re:/经济|金融|工商|会计|管理/ },
  { name:'计算机与信息学院',   re:/光电|计算机|信息|软件|通信/ },
  { name:'化学与化工学院',     re:/应化|化工|化学/ },
  { name:'纺织科学与工程学院', re:/纺织|卓复/ }
];
function collegeOf(cls){
  var s = String(cls == null ? '' : cls).replace(/\s+/g,'');
  if(!s) return '未分类';
  for(var i=0;i<COLLEGE_RULES.length;i++){
    if(COLLEGE_RULES[i].re.test(s)) return COLLEGE_RULES[i].name;
  }
  return '未分类';
}

function download(name, blob){
  var a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a); a.click();
  setTimeout(function(){ URL.revokeObjectURL(a.href); a.remove(); }, 800);
}
function csvEsc(v){
  var s = (v == null ? '' : String(v));
  if (typeof v === 'string' && (/^[\t\r\n]/.test(s) || /^\s*[=+@-]/.test(s))) s = "'" + s;
  return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g,'""') + '"' : s;
}
function csvBlob(rows){
  /* 带 BOM，Excel 打开不乱码 */
  return new Blob(['\uFEFF' + rows.map(function(r){ return r.map(csvEsc).join(','); }).join('\r\n')],
                  { type:'text/csv;charset=utf-8' });
}
function stamp(){
  var d = new Date(), p = function(n){ return (n<10?'0':'')+n; };
  return d.getFullYear()+p(d.getMonth()+1)+p(d.getDate())+'-'+p(d.getHours())+p(d.getMinutes());
}

function exportXlsx(rows, sheet, file) {
  const {XLSX} = root;
  const workbook = XLSX.utils.book_new();
  XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet(rows), sheet);
  XLSX.writeFile(workbook, file + '.xlsx');
}

root.SpatialBoardData = {createCloud, fetchResults, collegeOf, download, csvBlob, stamp, exportXlsx};
}(globalThis));
