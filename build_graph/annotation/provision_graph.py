import argparse, datetime as dt, hashlib, json, random, shutil
from pathlib import Path

parser=argparse.ArgumentParser();parser.add_argument('--source',required=True);parser.add_argument('--project',required=True)
args=parser.parse_args(); source=Path(args.source).resolve();project=Path(args.project).resolve();root=project/'build_graph'
assert project.name=='code' and root.name=='build_graph'
root.mkdir(parents=True,exist_ok=True)
for name in ['spec','data','runs','.secrets']:(root/name).mkdir(exist_ok=True)
for name in ['字段设计与抽样分析.md','extraction.schema.json','annotation_examples.jsonl','抽取提示词.txt','抽样核查记录.md','sample_manifest.json','deep_review_doc_ids.json']:
    target=root/'spec'/name
    if target.exists():raise RuntimeError('Refusing to overwrite existing file '+str(target))
    shutil.copy2(source/'outputs'/name,target)
shutil.copy2(source/'work'/'graph_pipeline.py',root/'graph_pipeline.py')
shutil.copy2(source/'work'/'provision_graph.py',root/'provision_graph.py')
shutil.copytree(source/'work'/'schema_deps',root/'_vendor',ignore=shutil.ignore_patterns('__pycache__','bin'))
for name in ['corpus.jsonl','claims_train.jsonl']:
    shutil.copy2(project/'raw_data'/'data'/name,root/'data'/name)
run_id=dt.datetime.now().strftime('%Y%m%d_%H%M%S')+'_gpt61sol_v1'
run=root/'runs'/run_id;run.mkdir()
claims=[json.loads(l) for l in (root/'data'/'claims_train.jsonl').read_text(encoding='utf-8').splitlines()]
eligible=[c for c in claims if c['evidence']]
rng=random.Random(20261219);sample=sorted(rng.sample(eligible,50),key=lambda c:c['id'])
(run/'audit_claims_50.jsonl').write_text(''.join(json.dumps(c,ensure_ascii=False)+'\n' for c in sample),encoding='utf-8')
hashes={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in ['spec/extraction.schema.json','spec/抽取提示词.txt','data/corpus.jsonl','data/claims_train.jsonl','graph_pipeline.py']}
config={'schema_version':'1.0','model':'gpt-6.1-sol','base_url':'https://api.openlux.ai/v1','workers':4,'semantic_attempts':3,'http_timeout_seconds':300,'pilot_doc_ids':[4709641,13734012,4983],'frozen_hashes':hashes,'audit':{'count':50,'seed':20261219,'source':'claims_train.jsonl','eligible':'claims with nonempty annotated evidence; NOINFO excluded because no gold evidence coverage can be measured','eligible_count':len(eligible),'scope':'known-evidence coverage, separate from extraction; not autonomous retrieval or truth-label accuracy'},'created':dt.datetime.now().astimezone().isoformat()}
(run/'config.json').write_text(json.dumps(config,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
(run/'progress.log').write_text(json.dumps({'time':dt.datetime.now().astimezone().isoformat(),'event':'CREATED','phase':'INITIALIZING','total_documents':5183,'model':config['model'],'audit_claims':50,'note':'No API request submitted yet.'},ensure_ascii=False)+'\n',encoding='utf-8')
(root/'current_run.txt').write_text(str(run)+'\n',encoding='utf-8')
(root/'.gitignore').write_text('.secrets/\n_vendor/\n__pycache__/\nruns/\ndata/\n',encoding='utf-8')
(root/'requirements.txt').write_text('jsonschema==4.26.0\n',encoding='utf-8')
(root/'README.md').write_text('''# SciFact论文全量结构化标注

模型：gpt-6.1-sol；接口：https://api.openlux.ai/v1。

先完成3篇pilot并检查结果，再后台执行全量标注。使用Python标准库调用OpenAI兼容接口；_vendor提供JSON Schema校验依赖。

目录：spec保存字段规范、schema和提示词；data保存冻结的原始输入副本；runs每次实验独立存放结果。

API Key保存在.secrets/api_key.dpapi，使用Windows当前用户DPAPI加密，不写入代码、配置、请求文件或日志。也可从进程环境变量OPENLUX_API_KEY读取。不要提交.secrets到版本库。

当前任务路径见current_run.txt。查看progress.log及live_status.json；初始化、逐篇完成、重试、60秒心跳、命题核验和最终状态均有记录。annotations/*.json为逐篇通过结构校验的结果；annotations.jsonl在阶段结束聚合。原始请求、响应及每次校验结果分别保留在requests和audit_requests。summary.json统计实际结果与接口报告的Token，包含失败重试开销，不推测货币费用。

断点续跑：python graph_pipeline.py --run-dir "任务绝对路径" --supervise

同一任务只能启动一个worker。恢复时重新校验已有成功记录，只请求未完成或失败的论文；不得修改冻结的输入、schema、prompt及代码。修改需建立新任务目录，不能混入旧版本结果。

50条命题从有人工证据的训练样本中固定随机抽取。先标注这些命题涉及的论文，产出证据覆盖报告，再完成其余论文。抽取请求始终仅含论文及schema，不含命题、标签或金标准证据；金标准仅出现在单独的覆盖核验请求中。此核验不代表自主检索或事实核验准确率，也不用于反向篡改抽取结果。

所有论文均进行JSON Schema、实体/句号引用、实体原文片段和数值原文校验。语义抽查为50条训练命题，由同一指定模型另次独立请求完成，仍需与人工金标准区别。语义复核发现遗漏/失真会如实报告，不伪装成通过。

UNUSABLE、NO_ASSERTIONS是有效抽取结果，不是API失败，也不是SciFact的NOINFO。异常文本不自动删除。失败记录、阻塞的命题核验、UNUSABLE和警告均独立统计。若认证、余额或模型不可用，任务PAUSED；不切换模型。

supervisor处理进程异常退出的有限重启；不会在余额不足等PAUSED状态无限重试。Windows退出登录、关机或断网期间不能保证持续计算，重启后按上述命令恢复。退出助手监视不会终止后台进程。
''',encoding='utf-8')
print(json.dumps({'root':str(root),'run_dir':str(run),'audit_claim_count':len(sample),'audit_doc_count':len({d for c in sample for d in c['evidence']}),'model':config['model']},ensure_ascii=False))
