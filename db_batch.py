# -*- coding: utf-8 -*-
"""쓰기 SQL 을 모았다가 한 번의 왕복으로 보내는 커서 (2026-12-23). 러너(미국)↔DB 왕복이 문장마다 약 0.2초라 종목 루프에서 큰 차이가 남.
사용: w = Batch(conn); 루프 안에서 w.execute(...) / execute_values(w, ...); 종목 하나 끝날 때 w.tick(); 루프 뒤 w.flush()
 · 결과를 읽는 select 에는 쓰지 말 것. · 묶음이 실패하면: 자동커밋 연결은 한 문장씩 다시 실행(문제 문장만 건너뛰고 알림), 아니면 그대로 오류."""
class Batch:
    def __init__(self, conn, every=20, max_bytes=2_000_000):
        self.connection, self.cur, self.every, self.max = conn, conn.cursor(), every, max_bytes
        self.buf, self.size, self.n, self.failed = [], 0, 0, 0
    def mogrify(self, sql, args=None): return self.cur.mogrify(sql, args)
    def execute(self, sql, args=None):
        q = sql if isinstance(sql, bytes) and args is None else self.cur.mogrify(sql, args)
        self.buf.append(q.rstrip().rstrip(b";")); self.size += len(q)
    def tick(self):
        self.n += 1
        if self.n % self.every == 0 or self.size > self.max: self.flush()
    def flush(self):
        buf, self.buf, self.size = self.buf, [], 0
        if not buf: return
        try: self.cur.execute(b";\n".join(buf))
        except Exception as e:
            if not self.connection.autocommit: raise
            print(f"묶음 저장 실패({str(e)[:120]}) — 한 문장씩 다시 저장", flush=True)
            for q in buf:
                try: self.cur.execute(q)
                except Exception as e2: self.failed += 1; print("  저장 실패:", str(e2)[:160].replace("\n", " "), flush=True)
        if not self.connection.autocommit: self.connection.commit()
