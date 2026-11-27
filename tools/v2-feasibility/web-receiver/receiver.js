// Test-only receiver, using the same pinned SDK as browser-receiver-poc.
import {SendspinPlayer} from '@sendspin/sendspin-js';
const storage={getItem:k=>localStorage.getItem('listening-v2-smoke.'+k),setItem:(k,v)=>localStorage.setItem('listening-v2-smoke.'+k,v),removeItem:k=>localStorage.removeItem('listening-v2-smoke.'+k)};
let receiver;
window.receiverDiagnostics=()=>receiver?({id:receiver.clientId,connected:receiver.isConnected,playing:receiver.isPlaying,format:receiver.currentFormat,volume:receiver.volume,progress:receiver.trackProgress}):null;
document.getElementById('connect').onclick=async()=>{
 try {
  receiver?.destroy();
  receiver=new SendspinPlayer({url:document.getElementById('url').value,clientName:'English Listening 2.0 Test Web',
   productName:'Web Player',manufacturer:'English Listening',softwareVersion:'2.0-dev-smoke',storage,
   codecs:['flac','pcm'],unpairedAccess:true});
  // Unlock in the gesture, before waiting for network, as required by browsers.
  await receiver.unlock();receiver.setVolume(15);await receiver.connect();
  document.getElementById('identity').textContent=receiver.clientId;
  document.getElementById('status').textContent='Connected · use the dedicated 2.0 plan to play';
 }catch(e){document.getElementById('status').textContent=String(e.message || e);}
};
document.getElementById('disconnect').onclick=()=>{receiver?.destroy();document.getElementById('status').textContent='Disconnected';};
window.addEventListener('pagehide',()=>receiver?.destroy());
