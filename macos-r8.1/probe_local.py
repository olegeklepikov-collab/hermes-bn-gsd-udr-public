"""Read a synthetic scan in a real, new Hermes CLI session. No model or external action."""
import sys, os, argparse, json, time, hashlib, subprocess
from pathlib import Path
from decimal import Decimal
from setup_macos import check, read, store, clean_env


def probe(root):
    b=root/'runtime/Hermes BN'
    home=b/'data'
    u=root/'runtime/Hermes UDR'
    check(read(root/'deployment/r8.1-state.json')['root']==str(root) and root.resolve()==root,'Wrong root')
    check(not (u/'state/authority/openrouter.key').exists(),
          'Run this offline test before adding the embedding key. After login use the native research test.')
    os.environ.clear()
    os.environ.update(original, HERMES_BN_ROOT=str(b),HERMES_HOME=str(home),
                      HERMES_SHARED_AUTH_DIR=str(home/'shared'),HERMES_UDR_ROOT=str(u))
    os.chdir(b/'workspace')
    sys.path.insert(0,str(b/'hermes-agent'))
    import model_tools
    from hermes_cli.config import load_config_readonly
    from tools.mcp_tool_discovery import register_mcp_servers
    from hermes_cli.lifecycle import invoke_hook
    config=load_config_readonly()
    servers={n:config['mcp_servers'][n] for n in ('context','udr')}
    check(all(s['enabled'] for s in servers.values()),'Connect both local tools first')
    register_mcp_servers(servers)
    sid='bn-local-r81-'+str(time.time_ns())
    folder=b/'workspace'/sid
    folder.mkdir(mode=0o700)
    pdf=folder/'check.pdf'
    print('Test directory',folder,flush=True)
    cfg=read(b/'Memory/settings.json')
    generate="""import sys,pymupdf as pdf
a=pdf.open();p=a.new_page(width=600,height=320)
p.insert_text((30,80),'SYNTHETIC BEFORE 20 AFTER 30',fontsize=22)
d=pdf.open();d.new_page(width=600,height=320).insert_image(p.rect,stream=p.get_pixmap(matrix=pdf.Matrix(2,2)).tobytes('png'))
d.save(sys.argv[1])
"""
    subprocess.run([cfg['document_python'],'-I','-B','-c',generate,pdf],check=True,timeout=45)
    events=[]
    def call(server,name,**kw):
        value=model_tools.handle_function_call('mcp__'+server+'__'+name,kw,session_id=sid,tool_call_id=sid+'-'+str(len(events)))
        raw=json.loads(value) if isinstance(value,str) else value
        check('error' not in raw,'Controlled call refused: '+str(raw)[:400])
        result=raw.get('result',raw)
        if isinstance(result,str):result=json.loads(result)
        check(isinstance(result,dict) and 'error' not in result and result.get('status') not in ('error','blocked'),
              'Operation blocked: '+str(result)[:350])
        action=kw.get('request',{}).get('action',name)
        events.append(action)
        print('OK',action,flush=True)
        return result
    def research(action,**kw):return call('udr','udr_research',request=dict(action=action,**kw))
    invoke_hook('on_session_start',session_id=sid,platform='cli')
    invoke_hook('pre_llm_call',user_message='Проверь учебный скан в '+str(pdf)+' и рассчитай изменение. Без внешних действий.',
                session_id=sid,platform='cli',turn_id=sid+'-probe')
    cat=call('context','document_catalogue',path=str(pdf),request_id=sid,required_phases=['plan','collect','analyse','verify','report'])
    cid=cat['corpus_id']
    from bn_memory.broker import Broker
    from bn_memory.documents import Documents
    docs=Documents(Broker(cfg))
    with docs.store.db() as db:
        rows=db.execute('SELECT id FROM document_sources WHERE corpus=?',(cid,)).fetchall()
    check(len(rows)==1,'Unexpected source count')
    did=rows[0][0]
    for _ in range(6):
        parsed=call('context','document_extract',doc_id=did)
        if parsed.get('status') not in ('partial','extracting'):break
    check(parsed['status']=='extracted' and parsed['metadata']['ocr_status']['status']=='complete','OCR incomplete')
    scan=call('context','document_read',doc_id=did,corpus_id=cid,unit=parsed['units'][0]['index'],phase='plan')
    check('BEFORE 20 AFTER 30' in json.dumps(scan),'Expected text absent from registered page')
    start=research('start',question='Проверить показания 20 и 30 в учебном скане.',mode='search',request_id=sid,corpus_id=cid)
    store(folder/'run.json',{'run_id':start['run_id'],'session_id':sid})
    for _ in range(6):
        intake=research('intake',doc_id=did,corpus_id=cid)
        if intake.get('registration_complete'):break
    check(intake.get('registration_complete') and intake.get('source_ids'),'UDR registration incomplete')
    diff=call('udr','udr_compare_rates',before=20,after=30)
    check(Decimal(diff['absolute_change'])==10 and Decimal(diff['relative_change_percent'])==50 and
          diff['causality_established'] is False,'Invalid calculation')
    state=research('status')
    check(state.get('bead_id') and state.get('run_id')==start['run_id'],'No task link')
    stopped=research('stop')
    check(stopped['materials_preserved'] and stopped['phase']=='stopped','Stop failed')
    result=dict(technical_probe=True,model_review=False,events=events,source_sha256=hashlib.sha256(pdf.read_bytes()).hexdigest(),
                source_ids=intake['source_ids'],calculation=diff,run_id=state['run_id'],bead_id=state['bead_id'],phase='stopped')
    store(folder/'proof.json',result)
    print('LOCAL PROBE OK',folder/'proof.json')


if __name__=='__main__':
    original=clean_env()
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('root',type=Path)
    probe(parser.parse_args().root)
