"""Verify only a disposable MA instance using its private bootstrap test state."""
import argparse
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request
import uuid

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--disposable',action='store_true')
    p.add_argument('--enable-airplay',action='store_true',help='Create AirPlay only in this disposable isolated instance')
    p.add_argument('--private-state',type=Path,default=Path('/data/v2-feasibility-private.json'))
    p.add_argument('--output',type=Path,default=Path('/data/v2-restart-report.json'))
    args=p.parse_args()
    if not args.disposable or os.environ.get('EL_V2_DISPOSABLE')!='1':p.error('Disposable test container only')
    state=json.loads(args.private_state.read_text())
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    report={'scope':'isolated_ma_restart_no_audio','checks':[]}
    def check(name,valid,**details):
        if not valid:raise RuntimeError('Restart check failed: '+name)
        report['checks'].append({'name':name,'passed':True,**details})
        print(json.dumps(report['checks'][-1]),flush=True)
    def request(path,payload=None,bearer=True):
        headers={'Accept':'application/json'}
        if bearer:headers['Authorization']='Bearer '+state['backend_token']
        data=json.dumps(payload).encode() if payload is not None else None
        if data:headers['Content-Type']='application/json'
        req=urllib.request.Request('http://127.0.0.1:8095'+path,data=data,headers=headers)
        with opener.open(req,timeout=15) as r:return json.load(r)
    def rpc(command,arguments=None):
        result=request('/api',{'message_id':uuid.uuid4().hex,'command':command,'args':arguments or {}})
        return result['result'] if isinstance(result,dict) and 'message_id' in result and 'result' in result else result
    for _ in range(50):
        try:info=request('/info',bearer=False);break
        except Exception:time.sleep(1)
    else:raise RuntimeError('Disposable MA not ready')
    check('onboarding_persisted',info.get('onboard_done') is True)
    me=rpc('auth/me')
    check('backend_token_and_identity_survive_restart',me.get('user_id')==state['bootstrap_user_id'] and me.get('role')=='admin')
    providers=rpc('config/providers',{'provider_domain':'filesystem_local'})
    check('single_filesystem_provider_persisted',len(providers)==1 and providers[0]['instance_id']==state['filesystem_instance_id'])
    step=rpc('config/providers/reconfigure',{'instance_id':state['filesystem_instance_id']})
    check('audio_path_persisted',step.get('type')=='form' and any(x['key']=='path' and x.get('value',x.get('default_value'))=='/media/english' for x in step.get('entries',[])))
    rpc('config/flows/abort',{'flow_id':step['flow_id']})
    players=rpc('players/all',{'return_unavailable':True,'return_disabled':True})
    check('catalog_available_after_restart',isinstance(players,list))
    tracks=rpc('music/tracks/library_items',{'limit':100,'offset':0})
    rows=tracks.get('items',[]) if isinstance(tracks,dict) else tracks
    report['synthetic_tracks_indexed_observed']=len(rows)
    if args.enable_airplay:
        existing=rpc('config/providers',{'provider_domain':'airplay'})
        if not existing:
            step=rpc('config/providers/setup',{'provider_domain':'airplay'})
            for _ in range(60):
                if step.get('type')!='progress':break
                time.sleep(.5);step=rpc('config/flows/get',{'flow_id':step['flow_id']})
            assert step.get('type')=='finish','AirPlay setup did not finish'
            report['airplay_setup_mode']='created_through_setup_flow'
        else:report['airplay_setup_mode']='reused_automatically_available_provider'
        configured=rpc('config/providers',{'provider_domain':'airplay'})
        check('airplay_provider_ready_without_ha_or_manual_fields',len(configured)==1 and configured[0].get('enabled') is True and configured[0].get('status')=='loaded')
        report['network_speaker_discovery_or_playback_tested']=False
    report['checks_passed']=len(report['checks']);report['status']='passed_scoped_restart_checks'
    args.output.write_text(json.dumps(report,indent=2)+'\n');args.output.chmod(0o600)
    print(json.dumps({'status':report['status'],'checks_passed':report['checks_passed'],'synthetic_tracks_indexed_observed':len(rows)}))
if __name__=='__main__':main()
