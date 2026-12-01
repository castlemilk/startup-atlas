import assert from 'node:assert/strict';
import { access, readFile } from 'node:fs/promises';
import test from 'node:test';
import { JSDOM } from 'jsdom';
import {
  COHORT_INDEX_PATH, COHORT_INDEX_URL, SITE_BASE, opportunityPath, selectCohort,
} from '../../scripts/opportunity-pages.mjs';

const dist = new URL('../../dist/', import.meta.url);

async function readPage(file, route = file) {
  const html = await readFile(new URL(file, dist), 'utf8');
  return new JSDOM(html, { url: new URL(route, SITE_BASE).href }).window.document;
}

function assertCanonical(page, url) {
  const tags = page.querySelectorAll('head link[rel~="canonical"]');
  assert.deepEqual(Array.from(tags, tag => tag.getAttribute('href')), [url]);
}

async function sitemapUrls(file) {
  const xml = await readFile(file, 'utf8');
  const sitemap = new JSDOM(xml, { contentType: 'application/xml' }).window.document;
  return new Set(Array.from(sitemap.querySelectorAll('urlset > url > loc'), loc => loc.textContent.trim()));
}

test('published entry pages link to the canonical cohort index without scripts', async () => {
  const index = await readPage(COHORT_INDEX_PATH);
  assertCanonical(index, COHORT_INDEX_URL);

  for (const [file, route] of [['index.html', './'], ['list.html', 'list.html']]) {
    const page = await readPage(file, route);
    const link = page.querySelector(`body a[href="./${COHORT_INDEX_PATH}"]`);
    assert.ok(link, `${file} is missing the cohort link`);
    assert.equal(link.href, COHORT_INDEX_URL);
    assert.match(link.textContent, /credits/i);
    assert.match(link.textContent, /programmes/i);
    for (const image of link.querySelectorAll('img[src^="./"]')) {
      await access(new URL(image.getAttribute('src'), new URL(file, dist)));
    }
  }
});

test('the generated sitemap preserves the curated site URLs', async () => {
  const curated = await sitemapUrls(new URL('../../web/sitemap.xml', import.meta.url));
  const published = await sitemapUrls(new URL('sitemap.xml', dist));
  for (const url of curated) {
    assert.ok(published.has(url), `sitemap is missing curated URL ${url}`);
  }
});

test('each reviewed opportunity has a linked HTML file and sitemap URL in the Pages build', async () => {
  const catalogue = JSON.parse(await readFile(new URL('data/catalogue.json', dist), 'utf8'));
  const cohort = selectCohort(catalogue.opportunities);
  assert.ok(cohort.length, 'the reviewed cohort is empty');

  const index = await readPage(COHORT_INDEX_PATH);
  const links = new Set(Array.from(index.querySelectorAll('body a[href]'), link => link.href));
  const listed = await sitemapUrls(new URL('sitemap.xml', dist));
  assert.ok(listed.has(COHORT_INDEX_URL), 'sitemap is missing the cohort index');

  for (const record of cohort) {
    const path = opportunityPath(record.id);
    const url = new URL(path, SITE_BASE).href;
    assert.ok(links.has(url), `cohort index is missing ${path}`);
    assert.ok(listed.has(url), `sitemap is missing ${path}`);
    assertCanonical(await readPage(path), url);
  }
});
