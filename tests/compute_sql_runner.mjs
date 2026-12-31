// 05_metrics.sql 회귀 테스트용 PGlite 실행기.
// Python(unittest)이 만든 작업 JSON을 받아
//   최소 스키마 생성 → 합성 픽스처 적재 → 05_compute.py 가 만든 STEP SQL 실행 → 스냅샷 SELECT
// 을 메모리 안 PGlite(PostgreSQL WASM)에서 그대로 수행하고 결과를 JSON으로 돌려준다.
// 외부 DB·네트워크는 사용하지 않는다.
//
// 사용법: node tests/compute_sql_runner.mjs <job.json> <out.json>

import fs from "node:fs";
import { PGlite } from "@electric-sql/pglite";

const [, , jobPath, outPath] = process.argv;
if (!jobPath || !outPath) {
  console.error("usage: node compute_sql_runner.mjs <job.json> <out.json>");
  process.exit(2);
}

const job = JSON.parse(fs.readFileSync(jobPath, "utf8"));
const db = new PGlite();
const started = Date.now();

function quoteIdent(s) {
  return '"' + String(s).replace(/"/g, '""') + '"';
}

try {
  await db.exec(job.schemaSql);

  const inserted = {};
  for (const t of job.tables) {
    const cols = t.columns;
    const colSql = cols.map(quoteIdent).join(",");
    const CHUNK = 400;
    let total = 0;
    for (let off = 0; off < t.rows.length; off += CHUNK) {
      const chunk = t.rows.slice(off, off + CHUNK);
      const params = [];
      const values = chunk.map((row) => {
        const ph = row.map((v) => {
          params.push(v);
          return "$" + params.length;
        });
        return "(" + ph.join(",") + ")";
      });
      const sql = `INSERT INTO ${quoteIdent(t.name)} (${colSql}) VALUES ${values.join(",")}`;
      const res = await db.query(sql, params);
      total += res.affectedRows ?? chunk.length;
    }
    inserted[t.name] = total;
  }

  const steps = [];
  for (const step of job.steps) {
    const t0 = Date.now();
    const res = await db.query(step.sql);
    steps.push({
      title: step.title,
      affectedRows: res.affectedRows ?? null,
      fields: res.fields ? res.fields.length : 0,
      ms: Date.now() - t0,
    });
  }

  const results = {};
  for (const q of job.queries) {
    const res = await db.query(q.sql);
    const raw = res.rows[0].j;
    results[q.key] = typeof raw === "string" ? JSON.parse(raw) : raw;
  }

  fs.writeFileSync(outPath, JSON.stringify({
    ok: true,
    inserted,
    steps,
    results,
    elapsedMs: Date.now() - started,
  }));
} catch (err) {
  fs.writeFileSync(outPath, JSON.stringify({
    ok: false,
    error: String(err && err.stack ? err.stack : err),
    elapsedMs: Date.now() - started,
  }));
  process.exitCode = 1;
} finally {
  await db.close();
}
