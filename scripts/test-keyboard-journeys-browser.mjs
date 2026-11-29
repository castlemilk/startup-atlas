// Keyboard journeys for #93 (UX-05): the manual keyboard/screen-reader
// journeys the issue's acceptance criteria call for, automated against the
// built site in real Chrome via the shared CDP transport. Screen-reader
// output itself cannot be automated here; what can is everything a
// keyboard user depends on and a screen reader builds on:
//
//   1. The first Tab stop on every app page is the skip link, it becomes
//      visible while focused, and Enter moves the user to its target
//      (the target is scrolled into view; focus lands on it when the
//      target is focusable).
//   2. A sequential Tab walk never loses focus to <body>, never lands on
//      an invisible element, never repeats an element (no trap, no
//      positive-tabindex reordering), and every focused element paints a
//      visible focus indicator (outline or shadow) under :focus-visible.
//   3. Shift+Tab walks the same order backwards.
//   4. The directory and entity journeys repeat at a mobile viewport.
//
// The static invariants (landmarks, labels, heading order) live in
// tests/accessibility.test.js; this suite covers the dynamic journeys.
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {join, resolve} from 'node:path';
import {launchBrowserTransport, unmappedExternalRequests} from './browser-transport.mjs';

const root = resolve('dist');
const graph = JSON.parse(await readFile(join(root, 'data/graph.json'), 'utf8'));
const entityImageUrls = graph.entities.map((entity) => entity.logo);
const transport = await launchBrowserTransport({root, profilePrefix: 'atlas-keyboard-chrome-'});
const address = transport.address;

const PAGES = [
  {path: '/', label: 'landing', ready: "!!document.querySelector('.atlas-wordmark')"},
  {path: '/list.html', label: 'directory', ready: "document.querySelector('#results-list')?.getAttribute('aria-busy')==='false'"},
  {path: '/entity.html?id=startup:canva', label: 'entity profile', ready: "!!document.querySelector('#entity-profile h1, #entity-profile h2')"},
  {path: '/partner.html?id=partner:airtree', label: 'partner profile', ready: "!!document.querySelector('#profile h1, #profile h2, main h1')"},
  {path: '/graph.html', label: 'graph explorer', ready: "!!document.querySelector('#graph-main')"},
  {path: '/treemap.html', label: 'treemap', ready: "!!document.querySelector('#treemap-main')"},
  {path: '/query.html', label: 'query console', ready: "!!document.querySelector('#query-main')"},
];

const describeFocus = `(() => {
  const el = document.activeElement;
  if (!el || el === document.body) return {tag: 'BODY'};
  const style = getComputedStyle(el);
  const rect = el.getBoundingClientRect();
  return {
    tag: el.tagName,
    id: el.id || '',
    cls: (el.getAttribute('class') || '').split(' ')[0],
    href: el.getAttribute('href') || '',
    text: (el.textContent || el.value || '').trim().slice(0, 40),
    visible: el.checkVisibility() && rect.width > 0 && rect.height > 0,
    outline: style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0,
    shadow: style.boxShadow !== 'none',
    rectTop: rect.top,
    rectBottom: rect.bottom,
  };
})()`;

try {
  const session = await transport.connect();
  const {command, evaluate, until} = session;
  const exceptions = session.exceptions;

  async function press(key, code, keyCode, modifiers = 0) {
    const character = key === 'Enter' && modifiers === 0 ? {text: '\r', unmodifiedText: '\r'} : {};
    await command('Input.dispatchKeyEvent', {type: 'keyDown', key, code, windowsVirtualKeyCode: keyCode, modifiers, ...character});
    await command('Input.dispatchKeyEvent', {type: 'keyUp', key, code, windowsVirtualKeyCode: keyCode, modifiers});
  }
  const tab = () => press('Tab', 'Tab', 9);
  const shiftTab = () => press('Tab', 'Tab', 9, 8);

  async function navigate(path, ready) {
    const generation = session.navigationCount;
    await command('Page.navigate', {url: address + path});
    await until(async () => session.navigationCount > generation, 'Navigation did not commit: ' + path);
    await until(() => evaluate(ready), 'Page did not become ready: ' + path);
    // Start every journey from the top of the tab order.
    await evaluate("document.activeElement?.blur(); window.scrollTo(0, 0); 'reset'");
  }

  async function checkSkipLink(page) {
    await tab();
    // Chrome moves focus asynchronously after the key event; wait for it.
    await until(async () => (await evaluate(describeFocus)).cls === 'skip-link' || (await evaluate(describeFocus)).href?.startsWith('#'), `${page.label}: first Tab stop is not the skip link`);
    const focus = await evaluate(describeFocus);
    assert.equal(focus.cls, 'skip-link', `${page.label}: first Tab stop must be the skip link, got ${JSON.stringify(focus)}`);
    assert.ok(focus.visible && focus.rectBottom > 0, `${page.label}: skip link must become visible while focused, got ${JSON.stringify(focus)}`);
    const target = await evaluate(`(() => {
      const link = document.querySelector('.skip-link');
      const el = document.querySelector(link.getAttribute('href'));
      return el ? {id: el.id, focusable: el.tabIndex >= -1 && (el.hasAttribute('tabindex') || /^(A|BUTTON|INPUT|SELECT|TEXTAREA)$/.test(el.tagName))} : null;
    })()`);
    assert.ok(target, `${page.label}: skip link target ${focus.href} must exist`);
    await press('Enter', 'Enter', 13);
    await until(async () => {
      const state = await evaluate(`(() => {
        const el = document.querySelector(document.querySelector('.skip-link').getAttribute('href'));
        const rect = el.getBoundingClientRect();
        return {active: document.activeElement === el, top: rect.top, bottom: rect.bottom, hash: location.hash};
      })()`);
      return state.active || (state.top < innerHeight && state.bottom > 0 && state.top > -50);
    }, `${page.label}: Enter on the skip link did not bring its target into view`);
  }

  async function checkTabWalk(page, steps) {
    const seen = [];
    let previous = null;
    for (let i = 0; i < steps; i++) {
      await tab();
      await until(async () => {
        const current = await evaluate(describeFocus);
        return current.tag !== 'BODY' && JSON.stringify(current) !== JSON.stringify(previous);
      }, `${page.label}: Tab ${i + 1} did not move focus to a new element`);
      const focus = await evaluate(describeFocus);
      const key = `${focus.tag}#${focus.id}.${focus.cls}:${focus.href}:${focus.text}`;
      assert.ok(focus.visible, `${page.label}: Tab stop ${i + 1} is not visible: ${key}`);
      assert.ok(focus.outline || focus.shadow, `${page.label}: Tab stop ${i + 1} has no visible focus indicator: ${key} ${JSON.stringify(focus)}`);
      assert.ok(!seen.includes(key), `${page.label}: Tab walk revisits ${key} (possible keyboard trap)`);
      seen.push(key);
      previous = focus;
    }
    // Shift+Tab must retrace the last step.
    await shiftTab();
    await until(async () => {
      const current = await evaluate(describeFocus);
      return JSON.stringify(current) !== JSON.stringify(previous);
    }, `${page.label}: Shift+Tab did not move focus backwards`);
    const back = await evaluate(describeFocus);
    const backKey = `${back.tag}#${back.id}.${back.cls}:${back.href}:${back.text}`;
    assert.equal(backKey, seen[seen.length - 2], `${page.label}: Shift+Tab must return to the previous Tab stop`);
    return seen;
  }

  await command('Page.enable');
  await command('Runtime.enable');
  await command('Network.enable');

  // Desktop journeys.
  await command('Emulation.setDeviceMetricsOverride', {width: 1440, height: 1050, deviceScaleFactor: 1, mobile: false});
  for (const page of PAGES) {
    await navigate(page.path, page.ready);
    await checkSkipLink(page);
    await navigate(page.path, page.ready);
    await checkTabWalk(page, 18);
    assert.deepEqual(exceptions, [], `${page.label}: journey raised unhandled exceptions`);
  }

  // Mobile journeys for the two highest-traffic surfaces.
  await command('Emulation.setDeviceMetricsOverride', {width: 390, height: 844, deviceScaleFactor: 2, mobile: true});
  for (const page of PAGES.filter((p) => ['directory', 'entity profile'].includes(p.label))) {
    await navigate(page.path, page.ready);
    await checkSkipLink(page);
    await navigate(page.path, page.ready);
    await checkTabWalk(page, 12);
    assert.deepEqual(exceptions, [], `${page.label} (mobile): journey raised unhandled exceptions`);
  }

  assert.deepEqual(unmappedExternalRequests(session, entityImageUrls), [], 'Keyboard journeys must only request local build assets and recorded entity images');
  console.log(`Keyboard journey checks passed: skip-link, Tab walk, focus visibility and Shift+Tab reversal on ${PAGES.length} app pages (desktop) plus directory and entity at a mobile viewport.`);
} finally {
  await transport.close();
}
