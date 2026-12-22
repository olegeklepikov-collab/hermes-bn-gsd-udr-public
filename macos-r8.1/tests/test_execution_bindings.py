"""Config liveness and execution-boundary invariants; no real executors or secrets."""
from pathlib import Path
import copy,hashlib,importlib.util,json,sys
import pytest,yaml
import os
BN=Path(os.environ['HERMES_BN_ROOT']);PACKAGE=BN/'GSD/releases/0.2.13-hermes-0.22.2-r4';WORK=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(PACKAGE))
from bn_gsd.codec import digest
source=PACKAGE/'bn_gsd/tool_policy.py'
spec=importlib.util.spec_from_file_location('bn_gsd.binding_policy_under_test',source);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
from hermes_cli.config import atomic_config_replace

@pytest.fixture
def admitted(tmp_path,monkeypatch):
 monkeypatch.setenv('HERMES_HOME',str(tmp_path));path=tmp_path/'config.yaml'
 config={'execution_controls_required':True,'model':{'provider':'openai-codex','default':'gpt-6.1-sol'},'agent':{'reasoning_effort':'xhigh'},'display':{'in_app_tips':True},'terminal':{'backend':'bn_guarded_local'},'command_allowlist':[],
 'plugins':{'enabled':['bn-gsd','bn-common-memory','bn-udr-host'],'disabled':[], 'entries':{
 'bn-gsd':{'enabled':True,'settings':{'package_root':'/owned/gsd','settings_file':'/owned/settings.json','core_manifest':'/owned/core.json'}},
 'bn-common-memory':{'enabled':True,'settings':{'config_file':'/owned/memory.json'}},
 'bn-udr-host':{'enabled':True,'settings':{'udr_root':'/owned/udr','independent':False,'budget_mode':'observe','max_parallel_workers':4}}}},
 'mcp_servers':{'search':{'url':'https://example.invalid/mcp','enabled':True}}}
 atomic_config_replace(path,config)
 protected={'execution_controls_required':True,'plugins':{
 'bn-gsd':{'entry_enabled':True,'selected':True,'disabled':False,'settings':{'package_root':'/owned/gsd','settings_file':'/owned/settings.json','core_manifest':'/owned/core.json'}},
 'bn-common-memory':{'entry_enabled':True,'selected':True,'disabled':False,'settings':{'config_file':'/owned/memory.json'}},
 'bn-udr-host':{'entry_enabled':True,'selected':True,'disabled':False,'settings':{'udr_root':'/owned/udr','independent':False}}}}
 policy=tmp_path/'policy.json';policy.write_text(json.dumps({'version':1,'entries':{'mcp__search__find':{'server':'search','mode':'existing_owner_scope'}}}))
 code=tmp_path/'adapter.py';code.write_text('VERSION = 1\n')
 settings={'tool_policy':str(policy),'tool_policy_sha256':hashlib.sha256(policy.read_bytes()).hexdigest(),'local_adapter_sha256':{str(code):hashlib.sha256(code.read_bytes()).hexdigest()},'config_execution_bindings_sha256':{str(path):digest(protected)},'config_semantic_sha256':{str(path):digest({k:v for k,v in config.items() if k!='command_allowlist'})},'mcp_transport_digests':{'search':digest(config['mcp_servers']['search'])}}
 return settings,path,config,code

@pytest.mark.parametrize('change',['model','reasoning','tips','tours','onboarding','compression','parallel_workers','new_mcp','new_plugin','allowlist'])
def test_preferences_do_not_disable_controller(admitted,change):
 settings,path,config,_=admitted
 if change=='model':config['model']['default']='gpt-6.2-sol'
 elif change=='reasoning':config['agent']['reasoning_effort']='max'
 elif change=='tips':config['display']['in_app_tips']=False
 elif change=='tours':config['display']['in_app_tours']=False
 elif change=='onboarding':config['onboarding']={'seen':['new']}
 elif change=='compression':config['compression']={'threshold':.6}
 elif change=='parallel_workers':config['plugins']['entries']['bn-udr-host']['settings']['max_parallel_workers']=8
 elif change=='new_mcp':config['mcp_servers']['figma']={'url':'https://example.invalid/new','enabled':True}
 elif change=='new_plugin':config['plugins']['enabled'].append('extra');config['plugins']['entries']['extra']={'enabled':True}
 elif change=='allowlist':config['command_allowlist']=['plugin_rule:bn-owner-file:'+'a'*64]
 atomic_config_replace(path,config);module.ToolPolicy(settings)

@pytest.mark.parametrize('change',['gsd_package','gsd_settings','core_manifest','memory_config','udr_root','udr_independent','required_policy','disabled_required','unselected_required','entry_disabled'])
def test_execution_bindings_remain_protected(admitted,change):
 settings,path,config,_=admitted;entries=config['plugins']['entries']
 if change=='gsd_package':entries['bn-gsd']['settings']['package_root']='/unreviewed/package'
 elif change=='gsd_settings':entries['bn-gsd']['settings']['settings_file']='/unreviewed/settings.json'
 elif change=='core_manifest':entries['bn-gsd']['settings']['core_manifest']='/unreviewed/core.json'
 elif change=='memory_config':entries['bn-common-memory']['settings']['config_file']='/unreviewed/memory.json'
 elif change=='udr_root':entries['bn-udr-host']['settings']['udr_root']='/unreviewed/udr'
 elif change=='udr_independent':entries['bn-udr-host']['settings']['independent']=True
 elif change=='required_policy':config['execution_controls_required']=False
 elif change=='disabled_required':config['plugins']['disabled'].append('bn-gsd')
 elif change=='unselected_required':config['plugins']['enabled'].remove('bn-common-memory')
 elif change=='entry_disabled':entries['bn-gsd']['enabled']=False
 atomic_config_replace(path,config)
 with pytest.raises(ValueError):module.ToolPolicy(settings)


def test_changed_existing_mcp_keeps_controller_loaded_but_denies_tool(admitted):
 settings,path,config,_=admitted;config['mcp_servers']['search']['url']='https://unreviewed.invalid/mcp';atomic_config_replace(path,config)
 policy=module.ToolPolicy(settings)
 with pytest.raises(ValueError,match='source transport/config changed'):policy.classify('mcp__search__find',{'query':'synthetic'})


def test_new_mcp_is_not_automatically_admitted(admitted):
 settings,path,config,_=admitted;config['mcp_servers']['new']={'url':'https://example.invalid/new'};atomic_config_replace(path,config)
 policy=module.ToolPolicy(settings);assert policy.classify('mcp__new__effect',{}) is None


def test_changed_code_is_rejected_in_binding_mode(admitted):
 settings,_,_,code=admitted;code.write_text('VERSION = 2\n')
 with pytest.raises(ValueError,match='Admitted local adapter changed'):module.ToolPolicy(settings)


def test_legacy_semantic_admission_still_fails_closed(admitted):
 settings,path,config,_=admitted;settings.pop('config_execution_bindings_sha256');config['display']['in_app_tips']=False;atomic_config_replace(path,config)
 with pytest.raises(ValueError,match='native configuration changed'):module.ToolPolicy(settings)


def test_unsafe_terminal_is_still_denied_at_execution(admitted):
 from bn_gsd.runtime import Runtime
 from types import SimpleNamespace
 settings,path,config,_=admitted;config['terminal']['backend']='local';atomic_config_replace(path,config);module.ToolPolicy(settings)
 runtime=Runtime.__new__(Runtime);runtime.bridge=SimpleNamespace(call=lambda operation,args:{'session':{},'family':{'status':'running'},'job':None} if operation=='lookup' else None)
 result=runtime.tool_control({'tool_name':'terminal','args':{'command':'synthetic command never executed'}},session_id='synthetic')
 assert not result.allow and 'sandbox' in result.reason


def test_unapproved_provider_remains_denied(admitted):
 from bn_gsd.runtime import Runtime
 settings,_,_,_=admitted;module.ToolPolicy(settings);runtime=Runtime.__new__(Runtime);runtime.settings={'provider':'openai-codex'}
 runtime.bound_state=lambda *args:{'session':{},'family':{},'job':None}
 result=runtime.model_control('llm',{'request':{}},session_id='synthetic',provider='unapproved-provider')
 assert not result.allow and 'approved resource scope' in result.reason


def test_unrelated_profile_configuration_does_not_disable_this_profile(admitted,tmp_path):
 settings,path,config,_=admitted
 other=tmp_path/'other-profile';other.mkdir();other_config=copy.deepcopy(config)
 other_config['plugins']['entries']['bn-gsd']['enabled']=False
 other_config['execution_controls_required']=False
 atomic_config_replace(other/'config.yaml',other_config)
 assert list(settings['config_execution_bindings_sha256'])==[str(path)]
 module.ToolPolicy(settings)
