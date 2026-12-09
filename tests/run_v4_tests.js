// Прогон 3: тест-кейсы, которые ждали экранов входа, смены статуса и администратора (TD-01…TD-03).
// Запуск: node run_v4_tests.js ../prototype/prototype.html  — печатает статус и фактический результат в JSON.
const { chromium } = require('playwright');
const path = require('path');
const file = 'file://' + path.resolve(process.argv[2]);
const R = {};
const rec = (id, ok, act) => { R[id] = { status: ok ? 'Пройден' : 'Не пройден', act }; };
const T = async (p, s) => (await p.locator(s).first().innerText()).replace(/\s+/g, ' ').trim();
const on = (p) => p.locator('.screen.on').getAttribute('id');
(async () => {
  const b = await chromium.launch();
  const ctx = await b.newContext({ viewport: { width: 1100, height: 900 } });
  const fresh = async (h = 's0') => { const p = await ctx.newPage(); await p.goto(file + '#' + h); await p.waitForTimeout(100); return p; };
  const toCode = async (p) => { await p.fill('#phonein', '+998 90 123 45 67'); await p.check('#consent'); await p.click('#getcode'); };
  let p;
  // TC-038 вход по номеру и коду
  p = await fresh(); await toCode(p); await p.fill('#smsin', '2580'); await p.click('#login');
  rec('TC-038', (await on(p)) === 's1' && (await p.locator('#s1 .item').count()) > 0, `Номер +998 90 123 45 67, код 2580: открыт экран «${await T(p, '#s1 .bar .t')}», сообщение «${await T(p, '#welcome')}»`);
  // TC-041 повторный вход не нужен 30 дней
  await p.click('#dm29');
  rec('TC-041', (await on(p)) === 's1', `Имитация «через 29 дней»: открыт экран «${await T(p, '#s1 .bar .t')}» без входа; «${await T(p, '#welcome')}»`);
  await p.close();
  // TC-039 код старше 5 минут
  p = await fresh(); await toCode(p); await p.click('#dm5'); await p.fill('#smsin', '2580'); await p.click('#login');
  rec('TC-039', (await on(p)) === 's0a' && /устарел/.test(await T(p, '#smsmsg')), `Имитация «прошло 5 мин 01 с», верный код 2580: вход не выполнен; «${await T(p, '#smsmsg')}»`);
  await p.close();
  // TC-040 5 неверных кодов
  p = await fresh(); await toCode(p);
  for (let i = 0; i < 5; i++) { await p.fill('#smsin', '1111'); await p.click('#login'); }
  await p.fill('#smsin', '2580'); await p.click('#login');
  rec('TC-040', (await on(p)) === 's0a' && /заблокирован/.test(await T(p, '#smsmsg')), `5 раз код 1111, потом верный 2580: вход не выполнен; «${await T(p, '#smsmsg')}»`);
  await p.close();
  // TC-042 группы по окнам
  p = await fresh('s8'); await p.click('#stafflogin');
  const groups = await p.locator('#s9 .grp b').allInnerTexts();
  rec('TC-042', groups.length === 2 && /11:50/.test(groups[0]) && /14:50/.test(groups[1]), `Группы сверху вниз: ${groups.map(g => '«' + g + '»').join(', ')}`);
  // TC-046 нельзя «Готов» минуя «Готовится»
  const c1039 = p.locator('.ord[data-no="1039"]');
  const btn = await c1039.locator('[data-next]').innerText();
  rec('TC-046', /Готовится/.test(btn) && !(/Готов ▸/.test(btn)), `У заказа № 1039 в статусе «Принят» есть только кнопка «${btn}». Действия «Готов» нет; статус «${await T(p, '.ord[data-no="1039"] .sts')}»`);
  // TC-047 одна смена — одно действие
  await c1039.locator('[data-next]').click();
  rec('TC-047', (await T(p, '.ord[data-no="1039"] .sts')) === 'Готовится', `После одного нажатия статус № 1039: «${await T(p, '.ord[data-no="1039"] .sts')}»`);
  // TC-049 время смены записано
  await p.locator('.ord[data-no="1039"] [data-hist]').click();
  const hist = await T(p, '.ord[data-no="1039"] .hist');
  rec('TC-049', /Готовится — \d\d:\d\d/.test(hist), `История № 1039: «${hist}»`);
  // TC-048 все заказы окна «Готов» одним действием
  const before = await p.locator('.ord').evaluateAll(es => es.filter(e => e.querySelector('.sts').textContent === 'Готовится').map(e => e.dataset.no));
  await p.locator('[data-allready="0"]').click();
  const after = await Promise.all(before.map(n => T(p, `.ord[data-no="${n}"] .sts`)));
  rec('TC-048', after.every(s => s === 'Готов'), `Заказы окна 11:50 в статусе «Готовится» (№ ${before.join(', ')}) после одного нажатия «Все готовы»: ${after.join(', ')}`);
  await p.close();
  // TC-057 добавить, изменить, снять
  p = await fresh('s8'); await p.fill('#slogin', 'admin'); await p.click('#stafflogin');
  await p.click('#additem'); await p.fill('#fname', 'Борщ'); await p.fill('#fw', '300 г'); await p.fill('#fprice', '15000'); await p.fill('#fstock', '20'); await p.click('#saveitem');
  const saved1 = await T(p, '#admmsg');
  const idx = await p.locator('#admmenu .mrow').count() - 1;
  await p.locator(`[data-edit="${idx}"]`).click(); await p.fill('#fw', '350 г'); await p.click('#saveitem');
  const w = await T(p, `#admmenu .mrow:nth-child(${idx + 1}) .m`);
  const salIdx = 3; await p.locator(`[data-onoff="${salIdx}"]`).click(); await p.click('#publish');
  const menu = await p.evaluate(() => { location.hash = 's1'; return [...document.querySelectorAll('#s1 .item .n')].map(e => e.textContent); });
  rec('TC-057', /сохранена/.test(saved1) && /350 г/.test(w) && menu.includes('Борщ') && !menu.includes('Салат «Свежий»'), `Добавлен «Борщ» 300 г, вес изменён на «${w.split(' · ')[0]}», салат снят; после публикации меню студента: ${menu.join(', ')}`);
  // TC-059 публикация одним действием
  const pubMsg = await p.evaluate(() => document.getElementById('admmsg').innerText);
  rec('TC-059', /опубликовано в 07:40/.test(pubMsg) && menu.includes('Борщ'), `Одно нажатие «Опубликовать меню»: «${pubMsg}»`);
  await p.close();
  // TC-058 цена 0
  p = await fresh('s8'); await p.fill('#slogin', 'admin'); await p.click('#stafflogin');
  await p.locator('[data-edit="0"]').click(); await p.fill('#fprice', '0'); await p.click('#saveitem');
  rec('TC-058', (await on(p)) === 's11' && /больше 0/.test(await T(p, '#itemmsg')), `Цена 0 у плова: остался экран Э-11; «${await T(p, '#itemmsg')}»`);
  await p.close();
  // TC-060 новая цена не меняет оплаченный заказ
  p = await fresh('s4'); await p.click('.pay[data-pay="payme"]'); await p.click('#paybtn');
  await p.evaluate(() => { location.hash = 's8'; }); await p.fill('#slogin', 'admin'); await p.click('#stafflogin');
  await p.locator('[data-edit="0"]').click(); await p.fill('#fprice', '26000'); await p.click('#saveitem'); await p.click('#publish');
  await p.evaluate(() => { location.hash = 's6'; }); await p.click('#checklink');
  const rc = await T(p, '#ordmsg'); const price = await p.evaluate(() => { location.hash = 's1'; return document.querySelector('#s1 .item .p').textContent; });
  rec('TC-060', /Плов × 1 — 24 000 сум/.test(rc) && /26 000/.test(price), `Цена плова в меню после публикации: ${price}; чек оплаченного заказа: «${rc}»`);
  await p.close();
  await b.close();
  console.log(JSON.stringify(R, null, 1));
})().catch(e => { console.error(e); process.exit(1); });
