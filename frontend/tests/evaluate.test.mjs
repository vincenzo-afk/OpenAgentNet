import assert from "node:assert/strict";
import test from "node:test";
import { cellsOf, comparable, difference, f1, follows, judge, printOf, range, readCsv, readSchema, readTable, toCsv, totalsOf } from "../src/lib/evaluate.ts";

const by = (method, more = {}) => ({ method, tolerance: 0, schema: "", ...more });

test("reads CSV with quotes, line breaks and semicolons", () => {
  assert.deepEqual(readCsv('a,b\r\n"x, ""y""\nz",2\n'), [["a", "b"], ['x, "y"\nz', "2"]]);
  assert.deepEqual(readCsv("a;b\n1,5;2"), [["a", "b"], ["1,5", "2"]]);
  assert.throws(() => readCsv('a\n"open'), /never closed/);
});

test("finds the questions, the expected answers and the models", () => {
  const t = readTable("id,question,expected,Model A,Model B\n1,2+2?,4,4,5\n2,3+3?,6,,6");
  assert.deepEqual([t.questions, t.expected, t.models, t.answers], [["2+2?", "3+3?"], ["4", "6"], ["Model A", "Model B"], [["4", ""], ["5", "6"]]]);
  assert.deepEqual(readTable('{"prompt":"a","expected":{"x":1},"M":"b"}\n{"prompt":"c","M":"d"}').expected, ['{"x":1}', ""]);
  for (const bad of ["", "question,expected\na,b", "[1]", "[{", "question,A,A\n1,2,3", "question,A"]) assert.throws(() => readTable(bad));
});

test("a missing answer is not evaluated, never wrong", () => {
  const t = readTable("question,expected,A\nq1,yes,yes\nq2,yes,\nq3,yes,no");
  const cells = cellsOf(t, by("exact"));
  assert.deepEqual(cells, [[true, null, false]]);
  const [a] = totalsOf(t, cells, by("exact"));
  assert.deepEqual([a.right, a.judged, a.missing, a.share], [1, 2, 1, 0.5]);
  const [none] = totalsOf(t, [[null, null, null]], by("hand"));
  assert.equal(none.share, null);
});

test("ways of scoring", () => {
  assert.equal(judge("Paris", " paris. ", by("exact")), true);
  assert.equal(judge("Paris", "It is Paris, of course", by("contains")), true);
  assert.equal(judge("1234.5", "So the total is 1,234.4", by("number", { tolerance: 0.1 })), true);
  assert.equal(judge("12", "Of 12 apples, 7 are left", by("number")), false);
  assert.equal(judge("5", "none", by("number")), false);
  assert.equal(judge("^y(es)?$", "YES", by("pattern")), true);
  assert.equal(judge('{"a":1,"b":[2]}', '```json\n{"b":[2],"a":1}\n```', by("json")), true);
  assert.equal(judge('{"a":1}', "not json", by("json")), false);
  assert.equal(f1("the red fox", "red fox"), 0.8);
  assert.equal(f1("a", "a a a"), 0.5);
  assert.throws(() => cellsOf(readTable("question,expected,A\nq,(,x"), by("pattern")), /Row 1/);
  assert.throws(() => cellsOf(readTable("question,A\nq,x"), by("exact")), /expected/);
});

test("structure is checked, and what is not understood is refused", () => {
  const s = readSchema('{"type":"object","required":["n"],"properties":{"n":{"type":"integer","minimum":1},"tags":{"type":"array","items":{"enum":["a","b"]}}},"additionalProperties":false}');
  assert.equal(follows({ n: 2, tags: ["a"] }, s), true);
  for (const bad of [{}, { n: 1.5 }, { n: 0 }, { n: 1, tags: ["c"] }, { n: 1, more: 1 }, [], null, { n: 1, constructor: 1 }]) assert.equal(follows(bad, s), false);
  assert.throws(() => readSchema('{"properties":{"a":{"pattern":"x"}}}'), /pattern/);
});

test("the range is wide for few questions", () => {
  const [low, high] = range(1, 1);
  assert.ok(low < 0.25 && high === 1);
  assert.ok(range(90, 100)[0] > 0.82 && range(90, 100)[1] < 0.95);
  assert.equal(range(0, 0), null);
});

test("runs are compared only with the same questions and settings", () => {
  const t = readTable("question,expected,A\nq1,1,1\nq2,2,3");
  const run = (table, cells, settings = by("exact")) => ({ id: "x", name: "n", at: "", print: printOf(table), settings, questions: table.questions, models: table.models, cells, totals: [] });
  const before = run(t, [[true, false]]), after = run(t, [[false, true]]);
  assert.ok(comparable(before, after));
  assert.deepEqual(difference(before, after), [{ model: "A", worse: ["q1"], better: ["q2"] }]);
  assert.ok(!comparable(before, run(t, [[true, true]], by("contains"))));
  assert.ok(!comparable(before, run(readTable("question,expected,A\nq1,1,1\nq2,9,3"), [[true, true]])));
  assert.deepEqual(difference(run(t, [[null, true]]), run(t, [[false, null]])), [{ model: "A", worse: [], better: [] }]);
});

test("a copy for spreadsheets starts no formulas", () => {
  assert.equal(toCsv({ questions: ["=1+1", 'a "b", c'], models: ["A"], cells: [[true, null]] }), 'question,A\r\n\'=1+1,right\r\n"a ""b"", c",NOT EVALUATED');
});
