// No browser/test dependency is required: render the actual TSX component.
// Run from frontend: node --test tests/tag-evidence.test.cjs
const assert = require("node:assert/strict");
const { test } = require("node:test");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const { createRequire } = require("node:module");
const ts = require("typescript");
const React = require("react");
const { renderToStaticMarkup } = require("react-dom/server");

function loadComponent(source) {
  const compiled = ts.transpileModule(fs.readFileSync(source, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  }).outputText;
  const result = { exports: {} };
  const requireFromSource = createRequire(source);
  const localRequire = name => name.startsWith(".")
    ? loadComponent(path.resolve(path.dirname(source), name + ".tsx"))
    : requireFromSource(name);
  vm.runInNewContext("(function(require, module, exports) {" + compiled + "\n})", {}, { filename: source })(
    localRequire, result, result.exports,
  );
  return result.exports;
}
const { PublicationTagChips, TagPublicationSources } = loadComponent(path.resolve(__dirname, "../src/components/TagEvidence.tsx"));
const render = (component, props) => renderToStaticMarkup(React.createElement(component, props));
const paper = (id, current = true) => ({ id, title: `Paper ${id}`, doi: `10.test/${id}`,
  venue: "Synthetic Journal", openalex_id: "W2884670852", publication_year: 2026, source_phrases: ["machine learning"],
  excerpts: ["The original abstract describes defect detection."], confidence: 0.8, is_current: current });
const tag = (id, included = true, current = true) => ({
  tag: { id, canonical_label: `Tag ${id}`, domain: null, parent_label: null },
  source_phrases: [], excerpts: [], confidence: 0.8, in_profile: included, is_current: current,
});

test("tag review labels SciBERT keywords and abstract excerpts and links to OpenAlex", () => {
  const html = render(TagPublicationSources, { sources: [paper("a"), paper("b"), paper("c")] });
  assert.match(html, /<summary[^>]*>Source publications \(3\)<\/summary>/);
  assert.equal((html.match(/<blockquote/g) || []).length, 3);
  assert.equal((html.match(/href="https:\/\/openalex.org\/works\/W2884670852"/g) || []).length, 3);
  assert.match(html, /Supporting keywords \(SciBERT\):/);
  assert.match(html, /Supporting abstract excerpts:/);
  assert.match(html, /Paper b/);
  assert.match(html, />Venue<\/dt>/);
  assert.match(html, /Synthetic Journal/);
  assert.match(html, />Year<\/dt>/);
  assert.match(html, />2026<\/dd>/);
  assert.doesNotMatch(html, /\/staff\/publications/);
  assert.match(html, /The original abstract describes defect detection\./);
  assert.doesNotMatch(html, /<details[^>]*\bopen/);
});

test("old evidence does not repeat internal freshness state in the source card", () => {
  const html = render(TagPublicationSources, { sources: [paper("a", false)] });
  assert.doesNotMatch(html, /Evidence needs refresh|Awaiting AI update/);
  assert.match(html, /The original abstract/);
});

test("legacy and manual tags get no fabricated source card", () => {
  assert.equal(render(TagPublicationSources, { sources: [] }), "");
});

test("publication tags link to review, with excess tags folded", () => {
  const html = render(PublicationTagChips, { tags: [1, 2, 3, 4, 5, 6].map(i => tag(String(i))) });
  assert.match(html, /href="\/staff\/tags#tag-1"/);
  assert.match(html, /<summary[^>]*>2 more tags<\/summary>/);
  assert.equal((html.match(/href=/g) || []).length, 6);
});

test("excluded tags retain evidence without a link to a nonexistent profile tag", () => {
  const html = render(PublicationTagChips, { tags: [tag("excluded", false, false)] });
  assert.match(html, /Excluded from profile/);
  assert.doesNotMatch(html, /Awaiting update/);
  assert.doesNotMatch(html, /href=/);
});

test("missing or invalid OpenAlex IDs keep source titles as plain text", () => {
  for (const openalex_id of [null, "", "A123", "https://example.invalid/W123", "javascript:alert(1)"]) {
    const html = render(TagPublicationSources, { sources: [{ ...paper("a"), openalex_id }] });
    assert.match(html, /Paper a/);
    assert.doesNotMatch(html, /href=/);
  }
  const html = render(TagPublicationSources, { sources: [{ ...paper("a"), openalex_id: "https://openalex.org/W2884670852" }] });
  assert.match(html, /href="https:\/\/openalex.org\/works\/W2884670852"/);
});

test("publication titles and abstract quotes cannot inject HTML", () => {
  const malicious = { ...paper("a"), title: '<img src=x onerror="alert(1)">',
    excerpts: ["<script>alert(1)</script>"] };
  const html = render(TagPublicationSources, { sources: [malicious] });
  assert.doesNotMatch(html, /<img|<script/);
  assert.match(html, /&lt;img/);
  assert.match(html, /&lt;script/);
});
