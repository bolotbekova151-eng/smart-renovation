import { useEffect, useMemo, useState } from 'react';
import { api } from './api/client';
import styles from './App.module.css';

const roomIcons = { living_room: '▤', bedroom: '▱', kitchen: '⌂', bathroom: '◌', hallway: '↗', other: '＋' };
const roomDescriptions = { living_room: 'Пространство для отдыха и встреч', bedroom: 'Комната для сна и отдыха', kitchen: 'Рабочая и обеденная зона', bathroom: 'Ванная и санитарная зона', hallway: 'Входная и проходная зона', other: 'Другое помещение' };
const surfaceNames = { wall: 'Стены', floor: 'Пол', ceiling: 'Потолок' };
const conditionNames = { unfinished: 'Без отделки', needs_repair: 'Нужен ремонт', ready: 'Готовая поверхность' };
const findingMeta = {
  price_above: { icon: '▲', label: 'Цена выше обычной' },
  price_below: { icon: '▼', label: 'Цена ниже обычной' },
  total_mismatch: { icon: '≠', label: 'Итог не сходится' },
  needs_clarification: { icon: '?', label: 'Нужно уточнить' },
  section_missing: { icon: '○', label: 'Не найден раздел' },
};
const money = (value) => new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 }).format(value || 0) + ' сом';

export default function App() {
  const [rooms, setRooms] = useState([]);
  const [surfaces, setSurfaces] = useState([]);
  const [catalog, setCatalog] = useState([]);
  const [apiStatus, setApiStatus] = useState('checking');
  const [step, setStep] = useState(0);
  const [room, setRoom] = useState('bedroom');
  const [scenario, setScenario] = useState('full_room');
  const [selected, setSelected] = useState(['wall', 'floor', 'ceiling']);
  const [details, setDetails] = useState({
    wall: { area_m2: '35', condition: 'unfinished', material_id: '' },
    floor: { area_m2: '16', condition: 'unfinished', perimeter_m: '16', material_id: '' },
    ceiling: { area_m2: '16', condition: 'unfinished', material_id: '' },
  });
  const [needsElectrical, setNeedsElectrical] = useState(false);
  const [needsPlumbing, setNeedsPlumbing] = useState(false);
  const [result, setResult] = useState(null);
  const [pdfFile, setPdfFile] = useState(null);
  const [pdfResult, setPdfResult] = useState(null);
  const [pasteText, setPasteText] = useState('');
  const [copied, setCopied] = useState(false);
  const [recognized, setRecognized] = useState(null);
  const [chatMsgs, setChatMsgs] = useState([]);
  const [chatInput, setChatInput] = useState('');
  const [chatBusy, setChatBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    Promise.all([api.health(), api.rooms(), api.surfaces(), api.materials()])
      .then(([health, roomData, surfaceData, materialData]) => {
        setApiStatus(health.status === 'ok' ? 'online' : 'offline');
        setRooms(roomData); setSurfaces(surfaceData); setCatalog(materialData);
      })
      .catch((err) => { setApiStatus('offline'); setError(`Не удалось подключиться к Backend: ${err.message}`); });
  }, []);

  const roomLabel = rooms.find((item) => item.code === room)?.name || room;
  const chosenSurfaces = useMemo(() => selected.map((key) => ({ key, ...(details[key] || {}) })), [selected, details]);

  function toggleSurface(key) {
    setSelected((current) => current.includes(key) ? current.filter((x) => x !== key) : [...current, key]);
  }
  function updateDetail(key, field, value) {
    setDetails((current) => ({ ...current, [key]: { ...current[key], [field]: value } }));
  }
  function changeScenario(value) {
    setScenario(value);
    if (value === 'full_room') setSelected(['wall', 'floor', 'ceiling']);
  }
  async function submitPdfCheck() {
    if (!pdfFile) { setError('Сначала выберите PDF-файл сметы.'); return; }
    if (pdfFile.type !== 'application/pdf' && !pdfFile.name.toLowerCase().endsWith('.pdf')) {
      setError('Можно загрузить только PDF-файл.'); return;
    }
    if (pdfFile.size > 10 * 1024 * 1024) {
      setError('Размер PDF не должен превышать 10 МБ.'); return;
    }
    setError(''); setLoading(true);
    try { setPdfResult(await api.checkEstimate(pdfFile, room, selected.length ? details[selected[0]].area_m2 : '')); }
    catch (err) { setError(err.message); }
    finally { setLoading(false); }
  }
  async function submitTextCheck() {
    if (pasteText.trim().length < 10) { setError('Вставьте текст сметы: по строке на позицию, например «Плитка м2 12 1200 14400».'); return; }
    setError(''); setLoading(true);
    try { setPdfResult(await api.checkText(pasteText)); }
    catch (err) { setError(err.message); }
    finally { setLoading(false); }
  }
  async function submitPhoto(file) {
    if (!file) return;
    if (file.size > 10 * 1024 * 1024) { setError('Размер файла не должен превышать 10 МБ.'); return; }
    setError(''); setLoading(true);
    try {
      const data = await api.recognize(file);
      setRecognized({ lines: data.lines.map((l) => ({ ...l, quantity: l.quantity ?? '', unit_price: l.unit_price ?? '', line_total: l.line_total ?? '', unit: l.unit || '' })), declared: data.declared_total_kgs ?? '', uncertain: data.uncertain_count, note: data.note });
    } catch (err) { setError(err.message); }
    finally { setLoading(false); }
  }
  function editLine(i, field, value) {
    setRecognized((r) => ({ ...r, lines: r.lines.map((l, idx) => idx === i ? { ...l, [field]: value, uncertain: false } : l) }));
  }
  async function submitRecognized() {
    const lines = [];
    for (const [i, l] of recognized.lines.entries()) {
      const q = Number(String(l.quantity).replace(',', '.')), p = Number(String(l.unit_price).replace(',', '.'));
      if (!l.description.trim() || !(q > 0) || !(p >= 0) || l.quantity === '' || l.unit_price === '') { setError(`Строка ${i + 1}: заполните название, количество и цену (или удалите строку).`); return; }
      const t = l.line_total === '' ? null : Number(String(l.line_total).replace(',', '.'));
      lines.push({ description: l.description.trim(), unit: l.unit.trim() || null, quantity: q, unit_price: p, line_total: Number.isFinite(t) ? t : null });
    }
    if (!lines.length) { setError('Добавьте хотя бы одну строку.'); return; }
    const declared = recognized.declared === '' ? null : Number(String(recognized.declared).replace(',', '.'));
    setError(''); setLoading(true);
    try { setPdfResult({ ...(await api.checkLines(lines, Number.isFinite(declared) ? declared : null)), filename: 'фото сметы' }); setRecognized(null); }
    catch (err) { setError(err.message); }
    finally { setLoading(false); }
  }
  async function askAssistant(question) {
    const q = (question ?? chatInput).trim();
    if (q.length < 2 || chatBusy || !pdfResult?.report) return;
    const rep = pdfResult.report;
    const context = {
      summary: rep.summary,
      findings: rep.findings.map((f) => ({ type: f.type, line: f.line, description: f.description, message: f.message, details: f.details })),
      questions_for_contractor: rep.questions_for_contractor,
      lines: (pdfResult.analysis?.line_items || []).slice(0, 60).map((l) => ({ description: l.description, unit: l.unit, quantity: l.quantity, unit_price: l.unit_price, line_total: l.line_total })),
    };
    const history = chatMsgs.slice(-6).map((m) => ({ role: m.role, text: m.text }));
    setChatMsgs((m) => [...m, { role: 'user', text: q }]); setChatInput(''); setChatBusy(true); setError('');
    try { const data = await api.chat(q, context, history); setChatMsgs((m) => [...m, { role: 'assistant', text: data.answer }]); }
    catch (err) { setChatMsgs((m) => [...m, { role: 'assistant', text: `Не удалось получить ответ: ${err.message}`, failed: true }]); }
    finally { setChatBusy(false); }
  }
  async function copyQuestions(list) {
    try { await navigator.clipboard.writeText(list.map((q, i) => `${i + 1}. ${q}`).join('\n')); setCopied(true); setTimeout(() => setCopied(false), 2000); }
    catch { setError('Не удалось скопировать. Выделите вопросы вручную.'); }
  }
  async function submitEstimate() {
    if (selected.length === 0) { setError('Выберите хотя бы одну поверхность.'); return; }
    for (const surface of selected) {
      const item = details[surface];
      if (!Number.isFinite(Number(item.area_m2)) || Number(item.area_m2) <= 0) {
        setError(`Укажите корректную площадь для поверхности «${surfaceNames[surface]}».`); return;
      }
      if (surface === 'floor' && item.perimeter_m && (!Number.isFinite(Number(item.perimeter_m)) || Number(item.perimeter_m) <= 0)) {
        setError('Укажите корректный периметр комнаты или оставьте поле пустым.'); return;
      }
    }
    setError(''); setLoading(true);
    try {
      const body = {
        scenario, room_type: room,
        surfaces: selected.map((surface) => {
          const item = details[surface];
          const entry = { surface, area_m2: Number(item.area_m2), condition: item.condition, material_id: item.material_id ? Number(item.material_id) : null };
          if (surface === 'floor' && item.perimeter_m) entry.perimeter_m = Number(item.perimeter_m);
          return entry;
        }),
        needs_electrical: needsElectrical,
        needs_plumbing: needsPlumbing,
      };
      const data = await api.estimate(body);
      setResult(data); setStep(4);
    } catch (err) { setError(err.message); }
    finally { setLoading(false); }
  }

  const steps = ['Комната', 'Тип ремонта', 'Параметры', 'Материалы', 'Результат'];
  const next = () => { setError(''); setStep((s) => Math.min(4, s + 1)); };
  const back = () => { setError(''); setStep((s) => Math.max(0, s - 1)); };

  return <div className={styles.app}>
    <header className={styles.header}>
      <a className={styles.brand} href="#top" onClick={() => setStep(0)}><span className={styles.brandMark}>S</span><span>smart<span className={styles.brandAccent}>renovation</span></span></a>
      <div className={styles.headerRight}><span className={`${styles.statusDot} ${apiStatus === 'online' ? styles.online : ''}`} />{apiStatus === 'online' ? 'Сервис подключён' : apiStatus === 'checking' ? 'Подключение…' : 'Backend недоступен'}</div>
    </header>

    <main id="top" className={styles.main}>
      {step === 0 ? <section className={styles.hero}>
        <div className={styles.heroCopy}>
          <div className={styles.eyebrow}><span /> ПЛАНИРУЙТЕ РЕМОНТ УВЕРЕННО</div>
          <h1>Ремонт начинается<br/><em>с понятного плана.</em></h1>
          <p className={styles.heroText}>Выберите комнату, укажите поверхности и материалы — Smart Renovation составит последовательность работ и предварительную смету.</p>
          <button className={styles.primaryButton} onClick={next} disabled={apiStatus !== 'online'}>Начать планирование <span>→</span></button>
          <div className={styles.heroNote}>Просто. Поэтапно. Без лишних догадок.</div>
          <button className={styles.heroSecondary} onClick={() => { setError(''); setPdfResult(null); setStep(5); }}>Уже есть смета от мастера? Проверить PDF →</button>
        </div>
        <div className={styles.heroVisual}>
          <div className={styles.visualLabel}>ВАШ РЕМОНТ — ПО ПЛАНУ</div>
          <div className={styles.roomIllustration}><div className={styles.window}><i/><i/><i/><i/></div><div className={styles.wallArt}/><div className={styles.floorLine}/><div className={styles.plant}>♧</div><div className={styles.sofa}><b/><i/><i/></div><div className={styles.rug}/></div>
          <div className={styles.floatingCard}><span className={styles.checkIcon}>✓</span><div><b>План готов</b><small>Этапы и список материалов</small></div></div>
        </div>
      </section> : step === 5 ? <section className={styles.panel}>
        <button className={styles.textButton} onClick={() => { setStep(0); setError(''); }}>← На главную</button>
        <div className={styles.stepEyebrow}>ДОПОЛНИТЕЛЬНАЯ ВОЗМОЖНОСТЬ</div>
        <h2>Проверка сметы мастера</h2>
        <p className={styles.muted}>Загрузите текстовый PDF или вставьте текст сметы: мы сверим цены со справочником, проверим арифметику и покажем, какие разделы стоит уточнить у бригады. Можно сфотографировать смету: мы распознаем строки, а вы их проверите и поправите.</p>
        {!pdfResult && recognized ? <div className={styles.resultCard}>
          <h3>Проверьте распознанные строки</h3>
          <p className={styles.muted}>{recognized.uncertain > 0 ? `Подсвечено строк, в которых мы не уверены: ${recognized.uncertain}. ` : ''}{recognized.note} Фото обработано внешним сервисом распознавания.</p>
          <div className={styles.pdfTableWrap}><table className={styles.pdfTable}>
            <thead><tr><th>Позиция</th><th>Ед.</th><th>Кол-во</th><th>Цена</th><th>Сумма</th><th></th></tr></thead>
            <tbody>{recognized.lines.map((l, i) => <tr key={i} className={l.uncertain ? styles.uncertainRow : ''}>
              <td><input className={styles.cellInput} aria-label={`Позиция ${i + 1}`} value={l.description} onChange={(e) => editLine(i, 'description', e.target.value)} />{l.uncertain && <small>? Проверьте значения</small>}</td>
              <td><input className={styles.cellInputS} aria-label="Единица" value={l.unit} onChange={(e) => editLine(i, 'unit', e.target.value)} /></td>
              <td><input className={styles.cellInputS} inputMode="decimal" aria-label="Количество" value={l.quantity} onChange={(e) => editLine(i, 'quantity', e.target.value)} /></td>
              <td><input className={styles.cellInputS} inputMode="decimal" aria-label="Цена" value={l.unit_price} onChange={(e) => editLine(i, 'unit_price', e.target.value)} /></td>
              <td><input className={styles.cellInputS} inputMode="decimal" aria-label="Сумма" value={l.line_total} onChange={(e) => editLine(i, 'line_total', e.target.value)} /></td>
              <td><button className={styles.textButton} aria-label={`Удалить строку ${i + 1}`} onClick={() => setRecognized((r) => ({ ...r, lines: r.lines.filter((_, idx) => idx !== i) }))}>✕</button></td>
            </tr>)}</tbody>
          </table></div>
          <p><label>Итог в смете, сом: <input className={styles.cellInputS} inputMode="decimal" value={recognized.declared} onChange={(e) => setRecognized((r) => ({ ...r, declared: e.target.value }))} /></label></p>
          <button className={styles.primaryButton} onClick={submitRecognized} disabled={loading}>{loading ? 'Проверяем…' : 'Проверить смету'} <span>→</span></button>
          <button className={styles.secondaryButton} onClick={() => setRecognized(null)}>Загрузить другое фото</button>
        </div> : !pdfResult ? <div className={styles.pdfUpload}>
          <label className={styles.pdfDrop}>
            <span>↑</span><b>{pdfFile ? pdfFile.name : 'Выберите PDF-файл сметы'}</b>
            <small>PDF · до 10 МБ · текстовый документ</small>
            <input type="file" accept="application/pdf,.pdf" onChange={(e) => { setPdfFile(e.target.files?.[0] || null); setPdfResult(null); setError(''); }}/>
          </label>
          <button className={styles.primaryButton} onClick={submitPdfCheck} disabled={loading || !pdfFile}>{loading ? 'Проверяем…' : 'Проверить смету'} <span>→</span></button>
          <label className={styles.secondaryButton} style={{ cursor: 'pointer', textAlign: 'center' }}>{loading ? 'Распознаём…' : 'Сфотографировать или загрузить фото / скан'}
            <input type="file" accept="image/*,application/pdf" capture="environment" hidden disabled={loading} onChange={(e) => { submitPhoto(e.target.files?.[0]); e.target.value = ''; }} />
          </label>
          <div className={styles.pdfHint}>Фото распознаётся внешним сервисом на сервере. Результат всегда можно поправить перед проверкой.</div>
          <div className={styles.pdfHint}>Или вставьте текст сметы (по строке на позицию):</div>
          <textarea className={styles.pasteBox} rows={6} value={pasteText} onChange={(e) => setPasteText(e.target.value)} placeholder={'Плитка керамическая м2 12 1200 14400\nКлей плиточный мешок 4 650 2600\nИтого: 17000'} />
          <button className={styles.secondaryButton} onClick={submitTextCheck} disabled={loading || pasteText.trim().length < 10}>{loading ? 'Проверяем…' : 'Проверить вставленный текст'}</button>
          <div className={styles.pdfHint}>Цены сравниваются со справочником ориентиров; условные ориентиры помечены как демонстрационные.</div>
        </div> : <div className={styles.pdfResults}>
          {(() => {
            const analysis = pdfResult.analysis || {};
            const report = pdfResult.report || null;
            const items = analysis.line_items || [];
            const issues = analysis.arithmetic_issues || [];
            const missing = analysis.possibly_missing_sections || [];
            const sectionLabels = { demolition: 'Демонтаж', electrical: 'Электрика', plumbing: 'Сантехника', rough_materials: 'Черновые работы', finish_materials: 'Чистовые материалы', waste_removal: 'Вывоз мусора', delivery: 'Доставка' };
            return <>
              <div className={styles.pdfSummary}>
                <div><b>Документ обработан</b><small>{pdfResult.filename}</small></div>
                <span>{items.length} {items.length === 1 ? 'позиция' : 'позиций'} найдено</span>
              </div>
              <div className={styles.pdfMetricGrid}>
                <div className={styles.pdfMetric}><small>Распознано позиций</small><b>{items.length}</b></div>
                <div className={styles.pdfMetric}><small>Арифметические ошибки</small><b className={issues.length ? styles.metricWarning : ''}>{issues.length}</b></div>
                <div className={styles.pdfMetric}><small>Итог в документе</small><b>{analysis.declared_total_kgs == null ? 'Не найден' : money(analysis.declared_total_kgs)}</b></div>
              </div>
              {report && <div className={styles.resultCard}>
                <h3>Что мы нашли: {report.summary.total_findings}</h3>
                <p className={styles.muted}>{report.summary.coverage_text}.{!report.summary.has_verified_references ? ' Подтверждённых цен в справочнике пока нет.' : ''}</p>
                {report.findings.length === 0 && <div className={styles.successNote}>Явных замечаний не нашли. Это не гарантия: проверка ориентировочная.</div>}
                {Object.entries(findingMeta).map(([type, meta]) => {
                  const group = report.findings.filter((f) => f.type === type);
                  if (!group.length) return null;
                  return <details key={type} className={styles.findingGroup} open={type !== 'section_missing'}>
                    <summary><span aria-hidden="true">{meta.icon}</span> <b>{meta.label}</b> · {group.length}</summary>
                    {group.map((f, i) => <p key={i} className={styles.findingText}>{f.line ? <small>Строка {f.line}{f.description ? `: ${f.description}` : ''}</small> : null}{f.message}{f.details?.reference_is_placeholder ? <span className={styles.demoBadge}>демо-ориентир</span> : null}</p>)}
                  </details>;
                })}
              </div>}
              {report && report.questions_for_contractor.length > 0 && <div className={styles.warningCard}>
                <b>Вопросы бригаде</b>
                {report.questions_for_contractor.map((q, i) => <p key={i}>{i + 1}. {q}</p>)}
                <button className={styles.secondaryButton} onClick={() => copyQuestions(report.questions_for_contractor)}>{copied ? 'Скопировано ✓' : 'Копировать вопросы'}</button>
              </div>}
              {report && <div className={styles.resultCard}>
                <h3>Спросить помощника про эту смету</h3>
                <p className={styles.muted}>Ответы ИИ опираются только на отчёт выше и справочник цен, не заменяют консультацию специалиста и могут содержать ошибки.</p>
                <div className={styles.pdfTags}>{['Что важнее всего уточнить у мастера?', 'Почему цена выше диапазона?', 'Что значит демо-ориентир?'].map((q) => <button key={q} className={styles.pdfTagMuted} style={{ cursor: 'pointer', border: 0 }} disabled={chatBusy} onClick={() => askAssistant(q)}>{q}</button>)}</div>
                <div role="log" aria-live="polite">{chatMsgs.map((m, i) => <p key={i} className={`${styles.chatMsg} ${m.role === 'user' ? styles.chatUser : styles.chatBot}`}><small>{m.role === 'user' ? 'Вы' : 'Помощник'}</small>{m.text}</p>)}{chatBusy && <p className={styles.muted}>Помощник думает…</p>}</div>
                <form onSubmit={(e) => { e.preventDefault(); askAssistant(); }} style={{ display: 'flex', gap: 8, marginTop: 10 }}>
                  <input className={styles.cellInput} style={{ minWidth: 0 }} maxLength={500} aria-label="Ваш вопрос" placeholder="Задайте вопрос по смете" value={chatInput} onChange={(e) => setChatInput(e.target.value)} />
                  <button className={styles.secondaryButton} type="submit" disabled={chatBusy || chatInput.trim().length < 2}>Спросить</button>
                </form>
              </div>}
              {issues.length > 0 ? <div className={styles.warningCard}>
                <b>Обнаружены возможные арифметические расхождения</b>
                {issues.map((issue, i) => <p key={i}>Строка {issue.line}: {issue.description}. Указано {money(issue.shown_total)}, расчёт по количеству и цене — {money(issue.calculated_total)} (разница {money(Math.abs(issue.difference))}).</p>)}
              </div> : <div className={styles.successNote}>В распознанных строках арифметические расхождения не обнаружены. Это не подтверждает рыночную обоснованность цен.</div>}
              <div className={styles.resultCard}>
                <h3>Позиции из сметы</h3>
                {items.length ? <div className={styles.pdfTableWrap}><table className={styles.pdfTable}>
                  <thead><tr><th>Позиция</th><th>Кол-во</th><th>Цена за ед.</th><th>Сумма</th><th>Проверка</th></tr></thead>
                  <tbody>{items.map((item, i) => <tr key={`${item.line}-${i}`}>
                    <td>{item.description}<small>Строка {item.line}</small></td>
                    <td>{item.quantity}</td><td>{money(item.unit_price)}</td><td>{money(item.line_total)}</td>
                    <td><span className={`${styles.pdfStatus} ${item.arithmetic_matches ? styles.pdfStatusOk : styles.pdfStatusBad}`}>{item.arithmetic_matches ? 'Сходится' : 'Проверить'}</span></td>
                  </tr>)}</tbody>
                </table></div> : <p className={styles.muted}>Не удалось уверенно распознать строки с количеством, ценой и суммой.</p>}
                {analysis.declared_total_kgs != null && <p className={styles.pdfTotal}>Сумма распознанных строк: <b>{money(analysis.parsed_line_totals_sum)}</b> · Итог в документе: <b>{money(analysis.declared_total_kgs)}</b></p>}
              </div>
              <div className={styles.resultCard}>
                <h3>Разделы, найденные в документе</h3>
                <div className={styles.pdfTags}>{(analysis.detected_sections || []).length ? analysis.detected_sections.map((code) => <span className={styles.pdfTag} key={code}>✓ {sectionLabels[code] || code}</span>) : <span className={styles.muted}>Не удалось определить разделы.</span>}</div>
                {missing.length > 0 && <><h3 className={styles.pdfSubheading}>Разделы, которые стоит уточнить</h3><p className={styles.muted}>Это не означает, что все эти работы обязательно нужны. Уточните применимость у мастера.</p><div className={styles.pdfTags}>{missing.map((code) => <span className={styles.pdfTagMuted} key={code}>{sectionLabels[code] || code}</span>)}</div></>}
              </div>
              {!report && (analysis.questions_for_contractor || []).length > 0 && <div className={styles.warningCard}><b>Вопросы для мастера</b>{analysis.questions_for_contractor.map((q, i) => <p key={i}>{i + 1}. {q}</p>)}</div>}
              <details className={styles.rawPdf}><summary>Показать извлечённый текст документа</summary><pre>{pdfResult.raw_text || 'Текст не возвращён.'}</pre></details>
              <p className={styles.pdfDisclaimer}>{report ? report.disclaimer : (analysis.note || 'Автоматическая проверка предварительная.')}</p>
              <button className={styles.secondaryButton} onClick={() => { setPdfResult(null); setPdfFile(null); setPasteText(''); setChatMsgs([]); setError(''); }}>Проверить другую смету</button>
            </>;
          })()}
        </div>}
        {error && <div className={styles.errorBox}>{error}</div>}
      </section> : <>
        <div className={styles.workflowHead}><div><div className={styles.eyebrow}>ВАШ ПЛАН РЕМОНТА</div><h1 className={styles.pageTitle}>{step === 4 ? 'Ваш план готов' : 'Давайте спланируем ремонт'}</h1></div><button className={styles.textButton} onClick={() => { setStep(0); setResult(null); }}>На главную ↗</button></div>
        <div className={styles.progress}>{steps.map((label, index) => <div key={label} className={`${styles.progressItem} ${index < step ? styles.progressActive : ''}`}><span>{index < step ? '✓' : index + 1}</span><small>{label}</small></div>)}</div>

        {step === 1 && <section className={styles.panel}><div className={styles.sectionHeading}><div><div className={styles.stepEyebrow}>ШАГ 01</div><h2>Какую комнату ремонтируем?</h2><p>Выберите помещение, для которого хотите составить план.</p></div></div><div className={styles.roomGrid}>{rooms.map((item) => <button key={item.code} onClick={() => setRoom(item.code)} className={`${styles.roomCard} ${room === item.code ? styles.selectedCard : ''}`}><span className={styles.roomIcon}>{roomIcons[item.code] || '⌂'}</span><b>{item.name}</b><small>{roomDescriptions[item.code]}</small>{room === item.code && <span className={styles.cardCheck}>✓</span>}</button>)}</div></section>}

        {step === 2 && <section className={styles.panel}><div className={styles.stepEyebrow}>ШАГ 02</div><h2>Какой ремонт планируете?</h2><p className={styles.muted}>Можно отремонтировать всю комнату или только выбранные поверхности.</p><div className={styles.choiceGrid}><button className={`${styles.choiceCard} ${scenario === 'full_room' ? styles.selectedCard : ''}`} onClick={() => changeScenario('full_room')}><span className={styles.choiceIcon}>⌂</span><b>Полный ремонт</b><small>План работ для всей комнаты: стены, пол и потолок.</small></button><button className={`${styles.choiceCard} ${scenario === 'partial' ? styles.selectedCard : ''}`} onClick={() => changeScenario('partial')}><span className={styles.choiceIcon}>▧</span><b>Частичный ремонт</b><small>Выберите только те поверхности, которые хотите обновить.</small></button></div>{scenario === 'partial' && <div className={styles.surfacePicker}><h3>Какие поверхности ремонтируем?</h3><div className={styles.surfaceOptions}>{surfaces.map((item) => <label key={item.code} className={`${styles.surfaceOption} ${selected.includes(item.code) ? styles.surfaceChosen : ''}`}><input type="checkbox" checked={selected.includes(item.code)} onChange={() => toggleSurface(item.code)}/><span>{surfaceNames[item.code]}</span><small>{item.unit}</small></label>)}</div></div>}</section>}

        {step === 3 && <section className={styles.panel}><div className={styles.stepEyebrow}>ШАГ 03–04</div><h2>Параметры и материалы</h2><p className={styles.muted}>Укажите площадь каждой поверхности и выберите отделочный материал. Цены в текущем каталоге демонстрационные.</p><div className={styles.surfaceForms}>{chosenSurfaces.map(({ key, ...item }) => <div className={styles.surfaceForm} key={key}><div className={styles.surfaceFormTitle}><span className={styles.surfaceBadge}>{key === 'wall' ? '▤' : key === 'floor' ? '▱' : '▰'}</span><div><b>{surfaceNames[key]}</b><small>Площадь и состояние поверхности</small></div></div><div className={styles.fieldGrid}><label>Площадь, м²<input type="number" min="0.1" step="0.1" value={item.area_m2} onChange={(e) => updateDetail(key, 'area_m2', e.target.value)}/></label><label>Состояние<select value={item.condition} onChange={(e) => updateDetail(key, 'condition', e.target.value)}>{Object.entries(conditionNames).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>{key === 'floor' && <label>Периметр комнаты, м<input type="number" min="0.1" step="0.1" placeholder="Например, 16" value={item.perimeter_m || ''} onChange={(e) => updateDetail(key, 'perimeter_m', e.target.value)}/><small>Нужен для расчёта плинтуса</small></label>}<label className={styles.materialField}>Материал<select value={item.material_id} onChange={(e) => updateDetail(key, 'material_id', e.target.value)}><option value="">Выберите материал</option>{catalog.filter((m) => !m.compatible_surface || m.compatible_surface === key).map((m) => <option key={m.id} value={m.id}>{m.name} · {m.price_kgs == null ? 'цена не указана' : `${money(m.price_kgs)} / ${m.unit}`}</option>)}</select></label></div></div>)}</div><div className={styles.extraOptions}><label><input type="checkbox" checked={needsElectrical} onChange={(e) => setNeedsElectrical(e.target.checked)}/> Нужны электрические работы</label><label><input type="checkbox" checked={needsPlumbing} onChange={(e) => setNeedsPlumbing(e.target.checked)}/> Нужны сантехнические работы</label></div></section>}

        {step === 4 && result && <section className={styles.results}><div className={styles.resultIntro}><div><div className={styles.stepEyebrow}>ПРЕДВАРИТЕЛЬНЫЙ РЕЗУЛЬТАТ</div><h2>{roomLabel}: план ремонта</h2><p>{result.scenario === 'full_room' ? 'Полный ремонт' : 'Частичный ремонт'} · {result.plan.length} этапов</p></div><span className={styles.demoPill}>DEMO · ориентировочно</span></div><div className={styles.resultGrid}><div className={styles.resultMain}><div className={styles.resultCard}><h3>Этапы ремонта</h3><div className={styles.timeline}>{result.plan.map((stage) => <div className={styles.timelineItem} key={`${stage.order}-${stage.code}`}><span className={styles.timelineNumber}>{String(stage.order).padStart(2, '0')}</span><div className={styles.timelineContent}><b>{stage.title}</b><p>{stage.description}</p>{stage.actions?.length > 0 && <ul>{stage.actions.map((action) => <li key={action}>{action}</li>)}</ul>}</div></div>)}</div></div><div className={styles.resultCard}><h3>Список материалов</h3>{result.purchase_list.length ? <div className={styles.purchaseList}>{result.purchase_list.map((item, index) => <div className={styles.purchaseRow} key={`${item.material_id}-${index}`}><div><b>{item.name}</b><small>{surfaceNames[item.surface] || item.surface} · {item.role === 'main_material' ? 'Основной материал' : 'Дополнительный материал'}</small></div><div className={styles.purchaseAmount}><b>{item.purchase_quantity == null ? 'Нужны данные' : `${item.purchase_quantity} ${item.unit}`}</b><small>{item.estimated_total_kgs == null ? 'Стоимость не рассчитана' : money(item.estimated_total_kgs)}</small></div></div>)}</div> : <p className={styles.muted}>Материалы не выбраны. Вернитесь к параметрам, чтобы добавить их.</p>}</div></div><aside className={styles.resultSide}><div className={styles.costCard}><div className={styles.stepEyebrow}>ПРЕДВАРИТЕЛЬНАЯ СМЕТА</div><h3>Ориентировочная стоимость</h3><div className={styles.costRange}><b>{money(result.costs.total.min_kgs)}</b><span>—</span><b>{money(result.costs.total.max_kgs)}</b></div><small>Минимальная и максимальная оценка</small><div className={styles.costBreakdown}><div><span>Материалы</span><b>{money(result.costs.materials.total_kgs)}</b></div><div><span>Работы</span><b>{money(result.costs.labor.min_kgs)} – {money(result.costs.labor.max_kgs)}</b></div></div><div className={styles.incompleteNote}>{result.costs.total.is_complete ? 'Расчёт сформирован по выбранным данным.' : 'Расчёт неполный: проверьте предупреждения и недостающие данные.'}</div></div>{result.warnings?.length > 0 && <div className={styles.warningCard}><b>Обратите внимание</b>{result.warnings.map((warning, i) => <p key={i}>{warning}</p>)}</div>}<button className={styles.secondaryButton} onClick={() => { setResult(null); setStep(3); }}>Изменить параметры</button><button className={styles.primaryButton} onClick={() => { setResult(null); setStep(0); }}>Новый расчёт <span>→</span></button></aside></div></section>}

        {error && <div className={styles.errorBox}>{error}</div>}
        {step < 4 && <div className={styles.navigation}><button className={styles.backButton} onClick={back} disabled={step === 1}>← Назад</button><div className={styles.navigationHint}>Шаг {step} из 4</div>{step === 3 ? <button className={styles.primaryButton} onClick={submitEstimate} disabled={loading || selected.length === 0}>{loading ? 'Рассчитываем…' : 'Составить план'} <span>→</span></button> : <button className={styles.primaryButton} onClick={next} disabled={step === 2 && scenario === 'partial' && selected.length === 0}>Продолжить <span>→</span></button>}</div>}
      </>}
    </main>
    <footer className={styles.footer}><span>© 2026 Smart Renovation</span><span>Планируйте ремонт с ясностью.</span></footer>
  </div>;
}
