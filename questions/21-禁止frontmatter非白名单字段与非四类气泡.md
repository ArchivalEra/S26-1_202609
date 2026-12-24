```json
{
  "status": "resolved",
  "settling": {
    "kind": "command",
    "steps": [
      {
        "argv": [
          "{python}",
          "-c",
          "import glob,re,sys;ok={'id','name','type','spec_version','title','last_updated','date','sources','符号排除','符号排除公式','符号强制'};fs=glob.glob('课程总览/**/*.md',recursive=True)+glob.glob('符号总览/**/*.md',recursive=True)+glob.glob('模板/**/*.md',recursive=True)+glob.glob('站点/*.md');bad=[(p,m.group(1)) for p in fs for t in [open(p,encoding='utf-8').read()] if t.startswith('---\\n') and t.find('\\n---',4)>0 for ln in t[4:t.find('\\n---',4)].splitlines() if (m:=re.match(r'^([A-Za-z0-9_\\u4e00-\\u9fff-]+):',ln)) and m.group(1) not in ok];sys.stdout.write('bad='+str(bad[:10])+'\\n');sys.exit(1 if bad else 0)"
        ]
      }
    ],
    "on_zero": "全部受管 Markdown 的 frontmatter 仅含白名单字段且无其他 tag",
    "on_nonzero": "仍有文件携带非白名单 frontmatter 字段"
  }
}
```

# Q21：禁止 Markdown frontmatter 非白名单字段与非四类气泡



## 目标

1. 全站页面 `.meta-chip-bar` 仅允许四类气泡：`⚡ 状态:`（由 `README.md` 课程状态表统一继承）、`🗓️ 日期:`（`date`）、`📅 更新:`（`last_updated`，由 git 推导且禁手改）、`📖 来源:`（`sources`）。
2. 受管 Markdown（`课程总览/`、`符号总览/`、`模板/`、`站点/*.md`）的 frontmatter 严格实行白名单制，仅允许 `id`、`name`、`type`、`spec_version`、`title`、`last_updated`、`date`、`sources`、`符号排除`、`符号排除公式`、`符号强制`；`stewards`、`category`、`course`、`tags`、`status` 及任何其他新增字段一律直接从文件删除，不得仅在渲染层隐藏。
3. 在 `.githooks/hook_lib.py`（提交闸门）、`.githooks/check-markdown.py` 与 `站点/plugins/completion-boundary.test.mjs`（产物四气泡 + `build.mjs` 源码 + Markdown 白名单）三处同步拦截，保证带非白名单 tag 的 `.md` 无法通过提交。
4. 清理历史废弃键时由 `hook_lib.py` 的 `normalized_for_compare` 忽略已废弃键块，确保 286 份历史文件的 `last_updated` 保持原提交日期不被刷成当日。
