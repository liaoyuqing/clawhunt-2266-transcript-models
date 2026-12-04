# 转写稿、说话人与分段表：模型与迁移

工单 S5-IP-002（Stage v · 个人 IP 内容助手）的交付仓库。内容是一组 PostgreSQL 16 表、配套 Alembic 迁移、应用层时间轴校验函数与人工编辑审计，全部在真实 PostgreSQL 16 实例上跑过 upgrade / downgrade / `alembic check` / pytest，原始输出保存在 `evidence/`。

## 1. 交付范围

| 交付物 | 位置 | 说明 |
| --- | --- | --- |
| 四张表的 ORM 模型 | `app/models/transcript.py` | `ip_transcripts`、`ip_speakers`、`ip_segments`、`ip_transcript_revisions`，统一审计字段与软删除 |
| 迁移脚本 | `alembic/versions/b1da10c9c535_create_ip_transcript_tables.py` | upgrade / downgrade 可逆，含 CHECK 约束与 raw_text 不可变触发器 |
| 时间轴校验 | `app/services/timeline.py` | `validate_timeline(segments)`：按 seq 排序后检查时间倒退与相邻重叠上限 200 ms |
| 人工编辑审计 | `app/services/editing.py` | 文字/说话人变更写 revision，并把 `ip_transcripts.version` 加 1 |
| 测试 | `tests/` | 47 个用例，数据库用例全部跑在 PostgreSQL 16 上 |
| 证据 | `evidence/` | 迁移、漂移检查、测试与环境信息的原始输出 |

`alembic check` 的零漂移结论额外做了库内核对：`evidence/alembic_check_with_trigger.log` 在 `pg_trigger` / `pg_proc` 里数到 raw_text 触发器与函数各 1 个后复跑 check，末行仍是 `No new upgrade operations detected.`；downgrade 后两者计数归零。

证据本身可用 `python scripts/verify_evidence.py` 离线复算：用 `app/services/timeline.py` 重算 AC3 五组用例并与 `evidence/offline_check.log` 逐字比对、用未绑定 Session 的 ORM 实例复现 AC4、对 `evidence/*.log` 逐一核对 `evidence/MANIFEST.sha256`，末行 `EVIDENCE VERIFY: PASS`。

## 2. 运行环境与依赖

实测环境：Python 3.11.9、SQLAlchemy 2.0.36、Alembic 1.14.0、psycopg 3.2.3、pytest 8.4.2、PostgreSQL 16.16。

```powershell
python -m pip install -r requirements.txt
```

数据库连接串只从环境变量 `DATABASE_URL` 读取（`postgresql+psycopg` 驱动），仓库、`alembic.ini` 与测试代码里都不保存账号口令。执行迁移前先准备一个空的 PostgreSQL 16 数据库并导出：

```powershell
$env:DATABASE_URL = '<PostgreSQL 16 连接串>'
```

测试套件在缺少 `DATABASE_URL` 时直接以用法错误退出，不会退回 SQLite：SQLite 不执行本模块依赖的 plpgsql 触发器，用它跑出来的绿色结果不能代表目标库。唯一例外是 `examples/offline_check.py` 用内存 SQLite 复现 CHECK 约束行为（SQLite 会执行 CHECK），那只是无数据库环境下的离线自检，正式证据仍来自 PostgreSQL 16。

没有本地 PostgreSQL 时，可用仓库根的 `docker-compose.yml` 起一个 `postgres:16`（口令从环境变量传入，`.env` 不入库），再用 `python scripts/wait_for_db.py` 等到就绪；本机开发环境没有 Docker，compose 未经本机执行，本机实测走的是已有的 PostgreSQL 16.16 实例。

## 3. 目录结构

```text
app/
  models/
    base.py           声明基类、统一审计列、软删除辅助、约束命名规范
    errors.py         ImmutableFieldError
    transcript.py     四张表的模型 + raw_text 写一次监听器
  services/
    timeline.py       validate_timeline
    editing.py        record_text_edit / record_speaker_change
alembic/
  env.py              从 DATABASE_URL 取连接串，metadata 即模型
  versions/           初始迁移
tests/
  conftest.py         真实 PostgreSQL 16 夹具
  test_migration.py   升级、降级、零漂移、约束与触发器是否落库
  test_constraints.py 数据库拒绝非法数据
  test_validate_timeline.py 三组规定场景与边界
  test_raw_text_immutable.py raw_text 不可更新
scripts/
  check_environment.py 打印工具链与数据库版本
  wait_for_db.py       轮询等待 PostgreSQL 就绪（Docker 场景）
  run_all.py           一条命令：upgrade → check → pytest → 离线自检
  verify_evidence.py   离线复算 AC3/AC4 并校验证据清单 sha256
  make_manifest.py     重新生成 evidence/MANIFEST.sha256
examples/
  offline_check.py    离线自检：AC2 SQLite 约束 + AC3 五组判据 + AC4 的 ORM 层拒绝
docker-compose.yml    postgres:16 起库（healthcheck，口令走环境变量）
evidence/             原始输出日志、MANIFEST.sha256 与复算日志
```

## 4. 表关系

```mermaid
erDiagram
    ip_transcripts ||--o{ ip_speakers : "1:N 说话人"
    ip_transcripts ||--o{ ip_segments : "1:N 分段"
    ip_speakers |o--o{ ip_segments : "0..1:N 归属说话人"
    ip_segments ||--o{ ip_transcript_revisions : "1:N 修订记录"
```

`ip_segments.transcript_id`、`ip_segments.speaker_id`、`ip_transcript_revisions.segment_id` 是物理外键。`project_id` 与 `audio_file_id` 指向其它工单负责的项目与音频服务，本单只保存 UUID，不建跨模块外键（依赖方用接口桩先行）。

## 5. 字段说明

### 5.1 统一审计列（四张表都有）

| 列 | 类型 | 空 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `id` | uuid | 否 | 应用生成 | 主键 |
| `org_id` | uuid | 否 | 无 | 租户隔离 |
| `site_id` | uuid | 是 | 无 | 所属场地；组织级数据为空 |
| `created_at` | timestamptz | 否 | `now()` | 创建时间 |
| `created_by` | uuid | 是 | 无 | 创建人 |
| `updated_at` | timestamptz | 否 | `now()` | 更新时间（ORM 侧 onupdate） |
| `deleted_at` | timestamptz | 是 | 无 | 软删除标记；非空即视为已删除 |

### 5.2 `ip_transcripts` 转写稿

| 列 | 类型 | 空 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `project_id` | uuid | 否 | 无 | 项目 ID（逻辑引用） |
| `audio_file_id` | uuid | 是 | 无 | 音频文件 ID（逻辑引用） |
| `engine` | varchar(64) | 否 | 无 | 引擎标识，如 `whisper-large-v3` |
| `language` | varchar(16) | 否 | `zh` | 语言代码 |
| `version` | integer | 否 | `1` | 每次人工保存加 1 |
| `status` | varchar(16) | 否 | `pending` | `pending` / `running` / `done` / `failed` |
| `char_count` | integer | 否 | `0` | 当前文本字符数 |
| `error_code` | varchar(64) | 是 | 无 | 失败原因码 |

### 5.3 `ip_speakers` 说话人

| 列 | 类型 | 空 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `transcript_id` | uuid | 否 | 无 | 外键 → `ip_transcripts.id`，级联删除 |
| `label` | varchar(64) | 否 | 无 | 引擎原始标签，如 `SPK_0` |
| `role` | varchar(16) | 否 | `unknown` | `host` / `guest` / `audience` / `unknown` |
| `display_name` | varchar(128) | 是 | 无 | 展示名 |

### 5.4 `ip_segments` 分段

| 列 | 类型 | 空 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `transcript_id` | uuid | 否 | 无 | 外键 → `ip_transcripts.id`，级联删除 |
| `seq` | integer | 否 | 无 | 同一转写稿内从 1 递增 |
| `speaker_id` | uuid | 是 | 无 | 外键 → `ip_speakers.id`，删除说话人时置空 |
| `start_ms` | bigint | 否 | 无 | 起始毫秒 |
| `end_ms` | bigint | 否 | 无 | 结束毫秒 |
| `text` | text | 否 | 空串 | 当前文本（人工可改） |
| `raw_text` | text | 否 | 无 | 引擎原文，写入后不可修改 |
| `confidence` | numeric(4,3) | 是 | 无 | 置信度 0–1 |
| `auto_modified` | boolean | 否 | `false` | 是否被后处理改过 |
| `edited` | boolean | 否 | `false` | 是否被人工改过 |

### 5.5 `ip_transcript_revisions` 修订记录

| 列 | 类型 | 空 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `segment_id` | uuid | 否 | 无 | 外键 → `ip_segments.id`，级联删除 |
| `field` | varchar(16) | 否 | 无 | `text` / `speaker_id` |
| `before_value` | text | 是 | 无 | 修改前值 |
| `after_value` | text | 是 | 无 | 修改后值 |
| `editor_id` | uuid | 是 | 无 | 编辑人 |
| `transcript_version` | integer | 否 | 无 | 本次保存后的转写稿版本号 |

## 6. 数据库约束

| 约束 | 表 | 规则 |
| --- | --- | --- |
| `ck_ip_segments_start_before_end` | ip_segments | `start_ms < end_ms`，`start_ms >= end_ms` 的行被数据库拒绝 |
| `ck_ip_segments_start_ms_non_negative` | ip_segments | `start_ms >= 0` |
| `ck_ip_segments_seq_positive` | ip_segments | `seq >= 1` |
| `ck_ip_segments_confidence_range` | ip_segments | `confidence` 为空或在 0–1 之间 |
| `uq_ip_segments_transcript_id_seq` | ip_segments | 同一转写稿内 `seq` 唯一 |
| `ck_ip_transcripts_status_allowed` | ip_transcripts | `status` 四值枚举 |
| `ck_ip_transcripts_version_positive` | ip_transcripts | `version >= 1` |
| `ck_ip_transcripts_char_count_non_negative` | ip_transcripts | `char_count >= 0` |
| `ck_ip_speakers_role_allowed` | ip_speakers | `role` 四值枚举 |
| `uq_ip_speakers_transcript_id_label` | ip_speakers | 同一转写稿内标签唯一 |
| `ck_ip_transcript_revisions_field_allowed` | ip_transcript_revisions | `field` 两值枚举 |
| `ck_ip_transcript_revisions_transcript_version_positive` | ip_transcript_revisions | `transcript_version >= 1` |

外键行为：删除转写稿级联删除说话人、分段与修订；删除说话人把分段的 `speaker_id` 置空，不丢分段。

## 7. `raw_text` 为什么改不了

引擎原文是审计基线，任何人工修改都必须落在 `text` 上并留下 revision。实现分两层：

1. ORM 层：`app/models/transcript.py` 给 `IpSegment.raw_text` 注册了 `set` 事件，对已持久化对象的二次赋值直接抛 `ImmutableFieldError`；`Session.before_flush` 再检查一次脏对象，防止绕过属性事件。
2. 数据库层：迁移创建 `trg_ip_segments_raw_text_immutable` 触发器，任何改变 `raw_text` 的 UPDATE 都会以 `ip_segments.raw_text is immutable` 失败，覆盖批处理、报表等绕过 ORM 的写入。

触发器只是 ORM 事件之外的第二道防线：日常写入在 ORM 层赋值瞬间就被拒，触发器只兜住绕过 ORM 的批量 UPDATE，不参与查询路径，也不承担读性能职责。触发器与函数在同一迁移里成对创建（`alembic/versions/b1da10c9c535_create_ip_transcript_tables.py:129`–`:144`）与删除（`:150`–`:151`），所以 `downgrade base` 之后两者计数为 0。

首次写入（INSERT）与写入相同值不受限制；`text`、`speaker_id`、`edited` 等字段照常可改。

这个拒绝不需要持久化对象或 Session：SQLAlchemy 在类定义时完成 mapper instrumentation，`IpSegment()` 实例化后第一次赋值成功、再赋不同值即抛 `ImmutableFieldError`，数据库只参与持久化。`scripts/verify_evidence.py` 用未绑定 Session 的实例复算并打印 `ORM_CASE=PASS`。

## 8. `validate_timeline(segments)`

输入可以是 ORM 对象、数据类或字典，只要有 `seq`、`start_ms`、`end_ms`。函数内部先按 `seq` 排序，再依次检查：

| 规则 | 错误码 | 判定 |
| --- | --- | --- |
| seq 为正 | `seq_not_positive` | `seq >= 1` |
| 起始非负 | `start_negative` | `start_ms >= 0` |
| 单段自洽 | `start_not_before_end` | `start_ms < end_ms` |
| seq 唯一 | `duplicate_seq` | 同一 seq 只出现一次 |
| 时间不倒退 | `time_reversed` | `cur.start_ms < prev.start_ms` 才报；留白（gap）合法 |
| 相邻重叠有上限 | `overlap_exceeds_limit` | `prev.end_ms - cur.start_ms > 200` 才报；200 ms 通过 |

留白不构成错误：`prev.end_ms < cur.start_ms` 时重叠量为负值，属正常时间轴。0–2000 接 2100–4000 实测 `ok=True`、`max_overlap_ms=0`、无 issue；只有后一段真正倒退（`start_ms` 小于前一段 `start_ms`）才报 `time_reversed`。

留白合法是设计规则，不是漏判：`time_reversed` 只在 `cur.start_ms < prev.start_ms` 时触发，留白时重叠量为负值，不进入任何 issue 分支；离线用例 `CASE=normal_gap_legal ok=True max_overlap_ms=0 codes=-` 就是这条规则的实测。

返回 `TimelineReport(ok, segment_count, max_overlap_ms, issues)`，`issues` 里每项带 `code`、`seq`、`detail`，`as_dict()` 可直接作为接口响应。`validate_timeline_or_raise` 在失败时抛 `TimelineValidationError` 并携带同一份报告。

示例（正常）：`[{seq:1,start_ms:0,end_ms:2000},{seq:2,start_ms:2100,end_ms:4000}]` → `ok=True`，`max_overlap_ms=0`。

示例（重叠超限）：`[{seq:1,start_ms:0,end_ms:2000},{seq:2,start_ms:1750,end_ms:3500}]` → `ok=False`，`issues=[{code:'overlap_exceeds_limit',seq:2,...}]`，`max_overlap_ms=250`。

示例（时间倒退）：`[{seq:1,start_ms:5000,end_ms:7000},{seq:2,start_ms:3000,end_ms:4800}]` → `ok=False`，`issues=[{code:'time_reversed',seq:2,...}]`。

## 9. 运行与测试

```powershell
# 1) 建表
python -m alembic upgrade head
# 2) 漂移检查（模型与库结构必须一致）
python -m alembic check
# 3) 回滚到空库，再升一次，验证可逆
python -m alembic downgrade base
python -m alembic upgrade head
# 4) 全量测试
python -m pytest -v
# 5) 环境信息
python scripts/check_environment.py
```

预期输出要点：`upgrade` 打印 `Running upgrade  -> b1da10c9c535, create ip transcript tables`；`alembic check` 打印 `No new upgrade operations detected.`；`pytest` 末行 `47 passed`。

`alembic check` 走 autogenerate 的 `compare_metadata`，比较范围是 SQLAlchemy metadata 与库中的表、列、约束、索引；触发器与 plpgsql 函数不在比较集合内，所以它们存在不会造成漂移。`evidence/alembic_check_with_trigger.log` 把这条结论做实：先在库里数到 `trg_ip_segments_raw_text_immutable` 与 `ip_segments_raw_text_immutable()` 各 1 个，再跑 check，末行仍为 `No new upgrade operations detected.`；downgrade base 后两者计数归零，再 upgrade 恢复 1/1。

### Docker 从零复现

没有现成 PostgreSQL 16 时，用仓库根的 compose 起库（本机没有 Docker，此路径未本机执行，仅作复现入口）：

```powershell
$env:POSTGRES_PASSWORD = '<自选口令>'
docker compose up -d
python scripts/wait_for_db.py      # 轮询到 SELECT 1 成功
docker compose exec -T db psql -U ipuser -d ipdb -c 'select version()'
python scripts/run_all.py          # upgrade → check → pytest → 离线自检
```

`scripts/run_all.py` 依次执行 `alembic upgrade head`、`alembic check`、`pytest -q`、`examples/offline_check.py`，任一步返回非 0 即整体非 0，全部通过时末行打印 `RUN_ALL_OK`。口令只经 `POSTGRES_PASSWORD` 环境变量进入 compose，`.env` 已在 `.gitignore` 中。

### 离线自检（无需数据库）

`examples/offline_check.py` 只依赖标准库与仓库内代码，不连数据库，做三件事：① 用内存 SQLite 从 `Base.metadata` 建表，插入 `start_ms == end_ms` 与 `start_ms > end_ms` 两行，断言都被 `IntegrityError` 拒绝，且约束名 `ck_ip_segments_start_before_end` 在 `sqlite_master` 的 DDL 里可见；② 用五个虚构时间轴验证 AC3 判据；③ 在未绑定 Session 的 `IpSegment` 实例上验证 AC4 的 ORM 拒绝。

```powershell
python examples/offline_check.py
```

预期输出（逐项 `CASE=... EXPECT=... ACTUAL=... RESULT=...`，末行固定）：

```text
AC2 CHECK constraint (in-memory SQLite, no PostgreSQL):
CASE=ac2_sqlite_constraint_name EXPECT=ck_ip_segments_start_before_end visible ACTUAL=ck_ip_segments_start_before_end visible RESULT=PASS
CASE=ac2_sqlite_start_equal_end EXPECT=IntegrityError ACTUAL=IntegrityError RESULT=PASS
CASE=ac2_sqlite_start_after_end EXPECT=IntegrityError ACTUAL=IntegrityError RESULT=PASS
CASE=ac2_sqlite_valid_row EXPECT=stored ACTUAL=stored RESULT=PASS
AC3 timeline rules (app/services/timeline.py):
CASE=normal_gap_legal EXPECT=ok=True,max_overlap_ms=0,codes=- ACTUAL=ok=True,max_overlap_ms=0,codes=- RESULT=PASS
CASE=overlap_250 EXPECT=ok=False,max_overlap_ms=250,codes=overlap_exceeds_limit ACTUAL=ok=False,max_overlap_ms=250,codes=overlap_exceeds_limit RESULT=PASS
CASE=time_reversed EXPECT=ok=False,max_overlap_ms=0,codes=time_reversed ACTUAL=ok=False,max_overlap_ms=0,codes=time_reversed RESULT=PASS
CASE=overlap_200_exact EXPECT=ok=True,max_overlap_ms=200,codes=- ACTUAL=ok=True,max_overlap_ms=200,codes=- RESULT=PASS
CASE=overlap_201 EXPECT=ok=False,max_overlap_ms=201,codes=overlap_exceeds_limit ACTUAL=ok=False,max_overlap_ms=201,codes=overlap_exceeds_limit RESULT=PASS
AC4 raw_text immutability (unbound ORM instance, no Session):
CASE=ac4_orm_assignment EXPECT=ImmutableFieldError ACTUAL=ImmutableFieldError RESULT=PASS
CASE=ac4_same_value EXPECT=no error ACTUAL=no error RESULT=PASS
OFFLINE RESULT: PASS
```

任一用例与预期不符即打印 `EXPECTED ...` 并以退出码 1 结束。plpgsql 触发器与 PG16 上的 CHECK 行为无法离线证明，仍需 PostgreSQL 16 上的 `python -m pytest -v`；`scripts/run_all.py` 把这一步串起来。

### 证据复算（无需数据库）

`scripts/verify_evidence.py` 把「正文数字 = 仓库代码 = 日志」变成可执行检查，同样不连数据库：

1. AC3：用 `app/services/timeline.py` 直接重算 `examples/offline_check.py` 的五组用例，逐组打印 `CASE=... EXPECT=... ACTUAL=... RESULT=... LOG_MATCH=OK`，与 `evidence/offline_check.log` 对应行逐字比对；
2. AC4：在未绑定 Session 的 `IpSegment` 实例上验证 `raw_text` 改值抛 `ImmutableFieldError`、同值重写不抛，打印 `ORM_CASE=PASS`；
3. 完整性：对 `evidence/*.log` 计算 sha256，与 `evidence/MANIFEST.sha256` 逐行比对，打印 `OK evidence/...`。

```powershell
python scripts/verify_evidence.py
```

末行 `EVIDENCE VERIFY: PASS`、退出码 0；输出保存为 `evidence/verify_evidence.log`。日志内容变更后，用 `python scripts/make_manifest.py` 重新生成清单（`verify_evidence.log` 是复算输出本身，不参与哈希）。

## 10. 实测结果

以下结果除「离线自检」「证据复算」两行外，均在 PostgreSQL 16.16 实例上现场跑出，原始输出见 `evidence/`：

| 项目 | 实测 | 证据 |
| --- | --- | --- |
| 迁移升级 | `Running upgrade  -> b1da10c9c535`，退出码 0 | `evidence/alembic_upgrade.log` |
| 迁移回滚 | `Running downgrade b1da10c9c535 ->`，退出码 0，四张表与触发器函数全部删除 | `evidence/alembic_downgrade.log` |
| 漂移检查 | `No new upgrade operations detected.`，退出码 0 | `evidence/alembic_check.log` |
| 漂移检查（触发器/函数计数 1/1 时） | `No new upgrade operations detected.`，退出码 0；downgrade 后两项计数 0/0，再 upgrade 恢复 1/1 | `evidence/alembic_check_with_trigger.log` |
| 版本状态 | 升级前后均为 `b1da10c9c535 (head)` | `evidence/alembic_current_before.log`、`evidence/alembic_current_after.log` |
| 离线自检 | `OFFLINE RESULT: PASS`，退出码 0（不连数据库） | `evidence/offline_check.log` |
| 证据复算 | `EVIDENCE VERIFY: PASS`，退出码 0（不连数据库）；AC3 五组重算与日志逐字一致、AC4 ORM 拒绝复现、10 个日志 sha256 全部 OK | `evidence/verify_evidence.log`、`evidence/MANIFEST.sha256` |
| 一键全流程 | `RUN_ALL_OK`，退出码 0（upgrade → check → pytest → 离线自检） | `evidence/run_all.log` |
| 测试 | `47 passed in 46.45s`，退出码 0 | `evidence/pytest.log` |
| 环境 | Python 3.11.9 / SQLAlchemy 2.0.36 / Alembic 1.14.0 / psycopg 3.2.3 / PostgreSQL 16.16 | `evidence/environment.log` |

测试覆盖：迁移与可逆性 11 项（含 4 项参数化的审计列检查）、数据库约束 11 项（含默认值与软删除）、时间轴校验 17 项、raw_text 不可变 8 项。

## 11. 对接说明与范围外

- 其它工单的项目、音频、任务调度通过 UUID 关联；本单不建跨模块外键，也不实现上传与转写调度。
- 未实现 REST 接口层：本单交付物是模型、迁移、校验函数与测试；接口层可直接复用 `validate_timeline_or_raise` 与 `record_*` 服务函数。
- 软删除只做标记，查询侧用 `Model.active()` 过滤；物理清理不属于本单。

## 12. 证据文件清单

```text
evidence/alembic_current_before.log  升级前的版本状态
evidence/alembic_downgrade.log       回滚到空 schema 的输出
evidence/alembic_upgrade.log         从空 schema 升级到 head 的输出
evidence/alembic_check.log           零漂移检查输出
evidence/alembic_check_with_trigger.log  触发器/函数在库（1/1）时的零漂移检查与往返计数
evidence/alembic_current_after.log   升级后的版本状态
evidence/offline_check.log           离线自检（AC2 SQLite 约束 + AC3 判据 + AC4 ORM 拒绝）输出与退出码
evidence/run_all.log                 一键全流程（upgrade/check/pytest/离线自检）输出与退出码
evidence/verify_evidence.log         证据复算：AC3 重算比对、AC4 ORM 复现、MANIFEST 校验
evidence/MANIFEST.sha256             除 verify_evidence.log 外全部证据日志的 sha256
evidence/pytest.log                  47 个用例的逐条结果
evidence/environment.log             工具链与数据库版本
```
