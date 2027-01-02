"""Check public source files and local documentation links without network access."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__", "backups", "releases",
        "data", "audio", "local", "reports", "generated", "dist", "build", ".build-cache",
        "playwright-report", "test-results", "test-media", ".cache", ".pytest_cache"}
PRIVATE_FILES = {".env", "app-config.json", "credentials.json", ".session.json", "secrets.yaml"}
PATTERNS = {
    "personal home directory": re.compile("/" + "Users" + r"/[^\s<>`]+"),
    "private network address": re.compile(r"(?<![\w.])192\.168\.\d{1,3}\.\d{1,3}(?![\w.])"),
    "private key": re.compile(r"-----BEGIN (?:[A-Z ]* )?PRIVATE KEY-----"),
    "GitHub credential": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
}


# Documentation images use example data and were visually reviewed for publication.
# Pin exact bytes so replacing an image requires a fresh privacy/content review.
REVIEWED_DOC_IMAGES = {
    "docs/assets/user-guide/now-playing.png": "2a0bcb1b28aabfae81867d9a5b6ec4f2b9a0a47dd026a67732b02c248cdaa86a",
    "docs/assets/user-guide/en/now-playing.png": "b2aaf15d317d01598e66e147e94a60e6ff625e9b0a8b692cfe87f0e46d7907b6",
    "docs/assets/user-guide/audio-fade.png": "efa965314c555feb52373932ec20658cb43c8fc9b082dc2335a0bd2a68521941",
    "docs/assets/user-guide/en/audio-fade.png": "d2700d455eccbef6c0f54015bae5c9bb38f94292b7918d37346281ccaf4aff1b",
    "docs/assets/user-guide/home-screen-tip.png": "d9b9afe4eb5683a4c3cc31cf851a931d1ddb94f0747ecae72212f7e65f16cea0",
    "docs/assets/user-guide/home-screen-ios.png": "95f2adfc052dcbd992ad41764ebbdfa0cc61b4f8d4995f22c67ccbb837d8a1d3",
    "docs/assets/user-guide/home-screen-android.png": "67e8c78430f5810d2c93c529004f52b76267ca7f83c74b3b4d9e101edcf620cd",
    "docs/assets/user-guide/en/home-screen-tip.png": "0059de6ac074bc22f97f492c3332f0da853fd32611558e2803e71c68f91c849f",
    "docs/assets/user-guide/en/home-screen-ios.png": "b6176e09070310cacf4ff1c01911e25c0ae5509099cce771957a2939b5b76572",
    "docs/assets/user-guide/en/home-screen-android.png": "423591a93c068dfdb693337a1e1dd6bb6259a7660608a37c0cbcdb6a98dfd386",
    "docs/assets/installation/update-network-en.png": "1b13b30b8e3e05c09ef4702dd71c420d96e0f21d62f7afb32a8a366a5ab007c7",
    "docs/assets/installation/update-network-zh.png": "35e600752f0991aee469960b717ef1b38d88229ccc615e8584ef31b6707b68d1",
    "docs/assets/installation/launcher-ready-zh.png": "6a1ab79ff0ed53ac5b3ee996d5e7dd04243a640280de5dfb3cfd87ff1306a35f",
    "docs/assets/installation/launcher-windows-zh.png": "fcd49ff6b9cddb5c5da7e2c7491be6808c11d344bb75c23d7d698006de12daf3",
    "docs/assets/installation/launcher-container-zh.png": "526756febd14505e52cc56b9150b884932cbfaa4d88c973728b5d41ff3e9778e",
    "docs/assets/installation/launcher-ready-en.png": "e3fe9cf1ea628ed66817f93905c3d5a6b35a6f7b72c88fa2868559493c0bb1ba",
    "docs/assets/installation/launcher-windows-en.png": "63e14ed9752aa4b6f34d588fa76a4d10679148c6264b81fe0eb6d7bacea8ec9a",
    "docs/assets/installation/launcher-container-en.png": "35aa154d04acdd9fe00ccf777dcccd41b2e011dc283761256043c8ba036d5058",
    "docs/assets/installation/nas-migration-en.png": "1bed127a5ad533fd8bcdc7e8a437b28eeddf6faf25f2c725659728a273d4b39f",
    "docs/assets/installation/nas-migration-zh.png": "c8cbcb92cee562089bb014b3bc360d4ad7b7f270a5267b453cc4e5c6af6b011c",
    "docs/assets/installation/server-v5-zh.png": "41b3632d370d708a20ae44b15fff83a6212dfb10201423d1e855184a429c4630",
    "docs/assets/installation/server-v5-en.png": "e0dd5f8b9292ba6d8353560ebb4187e9b8b62005983dfa01ecc58b87e88790af",
    "docs/assets/installation/preview-update-en.png": "d653c385120f0b5d8631c960279545aae01b53b5e1383f4018c6108a617f7bc9",
    "docs/assets/installation/preview-update-zh.png": "beb67899c93c9dd91b43408e69a04e8a680030361757372a875378b9eb423ad2",
    "docs/assets/installation/native-mac-zh.png": "00e33d47852fa6ef7d131ed07d53d402604b153f8fbd2bd47e39735fcc22a485",
    "docs/assets/installation/native-mac-en.png": "3e0e92410f432291204176f2853a2958de91443f18342d8d148d9ad241b8c048",
    "docs/assets/installation/windows-first-run-en.png": "e062135758f2465b1fe9bfb610501ba7b2048302bdf4479cdbcf3dab3e9d13d4",
    "docs/assets/installation/windows-first-run-zh.png": "009b1be8a1e0ed66b57e1d5f82b12dbbc4bc9e8f5cc2d6bb9f61752fa348cbfb",
    "docs/assets/installation/linux-nas-first-run-en.png": "6d36510afe1308a24ecf891ca55e375f75118280e20b0f5b00330ac19d6f5f54",
    "docs/assets/installation/linux-nas-first-run-zh.png": "009b1be8a1e0ed66b57e1d5f82b12dbbc4bc9e8f5cc2d6bb9f61752fa348cbfb",
    "docs/assets/user-guide/plan-paused.png": "b5159dd57c570ed22227dbf0f57e8d3107886311d3e4bc90b8e2755368615ecf",
    "docs/assets/user-guide/pause-plan.png": "b2b2ef4837a3979bc612e6f69f3ad48c54e87e8c0da5b2226d6231b04aaf73d1",
    "docs/assets/user-guide/en/plan-paused.png": "ab800f754ac73e348df4cc1196fea17a08b3ee6c98afb3042d334163179e9148",
    "docs/assets/user-guide/en/pause-plan.png": "8674b1fdda7a4c98477968454015c1c9f90535ea8474367b055aeff4b06deda2",
    "docs/assets/user-guide/en/schedule-warning.png": "535098d0a7d0c29436fbb6ad8b7f2994c60e98b4e8824bdbc7a4652d27e389bc",
    "docs/assets/user-guide/schedule-warning.png": "32d68aabda0861950ab484d4c5dbad513a41756e7662ad0ec1651912236bdc94",
    "docs/assets/user-guide/migration.png": "ab60a67b150af1728ab068a5e9ca531c3b38c1c3e933856dd0713546221152b0",
    "docs/assets/user-guide/update-progress.png": "5933ef97991cbb56e840c2734d3796d9b5d33a92009cf1d0168101b678cee42b",
    "docs/assets/user-guide/version-info.png": "6711754320f82c672a46d5fac4627d990908062321756e762095a0d32f31c3c9",
    "docs/assets/user-guide/en/migration.png": "0ae91d1cd3a237260cf0cee1a94ed30c20e8c172c8f8aa2314b387af62131b11",
    "docs/assets/user-guide/en/update-progress.png": "9ec8ff8e30f6b7349b30be835ce43676e85279dbd0bb6f3bfb73c35285cc0b10",
    "docs/assets/user-guide/en/version-info.png": "178d5a9a371b7303a30bd3ac4cda65db9929930c874888e625b8ef2ec017ef24",
    "docs/assets/user-guide/save-device-required.png": "36ad6e4480c7c2af50fd28737c67a11ccb3f01c6dcfb3696e469042dcddf82e6",
    "docs/assets/user-guide/en/save-device-required.png": "3c0bca89c3e75210a89ae141d9eeb0f8d603ea32f04399be97beb1d9220e2429",
    "docs/assets/user-guide/en/plan-cover-picker.png": "674a300a52b86d0774a45fde2918561963df3613c09af8ae0611bf4bf6255aab",
    "docs/assets/user-guide/plan-cover-picker.png": "e58050da398610efee8d16bf4e20fd1add158146d1bc71c10652497ff113d8ce",
    "docs/assets/user-guide/listening-daily.png": "e35de0a8fa017e1ecb226ac6804696a08e140d09483b9444af8b626f61d89ae9",
    "docs/assets/user-guide/listening-history.png": "60d1ec650b3f0cd4239426d1bcdc7ec55086b41ccc8b2db20c4738f877a77f78",
    "docs/assets/user-guide/en/listening-daily.png": "e8cc935c7e4a182e8fd83cf51359a51f26b774c2956309870615ac007c32644b",
    "docs/assets/user-guide/en/listening-history.png": "49395afe16ff37bbedea3ce2bfa04b18490b43b181c5bdd4d24c974bcf7ee124",
    "docs/assets/user-guide/mobile-plans.png": "822a306689d9cda8a77153472e8bda2efae5342d9253c484cf1c89b19d4d2cb8",
    "docs/assets/user-guide/en/mobile-plans.png": "b0bf4aaf11484646343bfae911f7465af1ce06866076b2ecbfe9843832779734",
    "docs/assets/user-guide/create-account.png": "566b5e4453511f39ef153d610977a4d35906a716d806ff69c0d223d66de6170a",
    "docs/assets/user-guide/en/create-account.png": "59555c30a0299094ce3a74560005e479ec05736b6e869b9d3b38e60c3d8ad5d1",
    "docs/assets/user-guide/en/browser-receiver.png": "36d0af507f5627b26d6a1f115aba519930cb24fa14171172d5a365c6039cf495",
    "docs/assets/user-guide/en/change-speaker.png": "0e2fc609174f8f386d9492ffd43e35723557315abd3c65fb06ab5889d6c36d8b",
    "docs/assets/user-guide/en/choose-audio.png": "2dbd3e054263c08fe1d3c0c8c7e6310c9d4248ee62aa2171f8dd7625e7683139",
    "docs/assets/user-guide/en/library.png": "10903b059473dd8aa9ad6279b8b0d6ca0afc7b28e691129efb4197c824fe03b6",
    "docs/assets/user-guide/en/my-plans.png": "55af8f596e84a24522de5f8730d3c2609006b21a90da26d3212fe2611a79252a",
    "docs/assets/user-guide/en/past-plan-detail.png": "c1871cc6a594ebeccadc91ce42b8bfa3adb3cd29bc98d07f762fea2fd393a41a",
    "docs/assets/user-guide/en/past-plans.png": "18033f33ae4b8870e21d90dad3bbc38b1a092672bd870d31283e016b4ca6fa21",
    "docs/assets/user-guide/en/playback.png": "3ab2623df4c1fa88905e66fb6936d1eea1e06ef93a339a02717ebae0867a10f3",
    "docs/assets/user-guide/en/track-list.png": "7a72f39e03a1b44eeb4b04adafe89a48c5782113d0acf0080dd806dd229135a6",
    "docs/assets/user-guide/en/playlist-editor.png": "be2264a7dcc4883ad3658411d38ba6ace3642912012a3d8f2b70827f8971d973",
    "docs/assets/user-guide/en/sign-in.png": "e2af0ae4d40c69486259a24f569e1875f99c79ba82583dbf23c3cd3cacd2390b",
    "docs/assets/user-guide/en/voice-prompts.png": "ee44cfdfd1aa6d9787615a8e608f3037ef302bb9503c20aef4669817f7fb8b3f",
    "docs/assets/user-guide/en/weekly-schedule.png": "15a34687b97e058882d1226f4ee6a223282d30d6748ac674603aeea0eee1830d",
    "docs/assets/user-guide/browser-receiver.png": "cdc059a81ceb3b4e4f95e2fb9bcec8806b3864949b9b66bb56c67582429197ea",
    "docs/assets/user-guide/change-speaker.png": "ccb1af7eb514351f20d438c581eb5a4641f8204a9cbdb6efcb1737723f8a0bdb",
    "docs/assets/user-guide/choose-audio.png": "572285bc040792ed5184445cf2f2419bfe5347f4531a392a8e28493feef1a76f",
    "docs/assets/user-guide/library.png": "c499b1df39864c10c294a9ba0d96a1179b46d56a90084adfd78c63f9f014675b",
    "docs/assets/user-guide/my-plans.png": "f0f5c533f32a66cab6e7f97ae4854cb035ff9a21eace2a342f8ffdde2a6b4a96",
    "docs/assets/user-guide/past-plan-detail.png": "bb2587acafb4efdfd040187d4f6458eb297a72f521a299c812ad4b5fc23a6300",
    "docs/assets/user-guide/past-plans.png": "bad723cf06bd29e25d5188eaad160deda033adfe8f5eb5d07112bfc2337f60d4",
    "docs/assets/user-guide/playback.png": "decb2c11c67739fbe1cdcac1b8eb050c6cc638cc14bf18a03766be70377dc25c",
    "docs/assets/user-guide/track-list.png": "5d590026a109c4c6a22a5cb523101f549f3e9fc204b91ebc00881d9a77173fe4",
    "docs/assets/user-guide/playlist-editor.png": "abda877c6eb9b1d27ee617e71e1040e3a95ef18738d343e2ece28ec9f2879ea2",
    "docs/assets/user-guide/sign-in.png": "d109043cb0f83e7f82a497012393a0ca53aa6d3935ae1e3363bd063394f2a708",
    "docs/assets/user-guide/voice-prompts.png": "26836b3a33c2b55cf2765b8b7afeaed0ec153c2b5a8deb64594904b681c75446",
    "docs/assets/user-guide/weekly-schedule.png": "7de67a6138e3c247c72b12385e19fa94b285b3f20855e1e9f259514e3a5bcd3c",
    "docs/design/assets/browser-receiver-offline.png": "f0e34eaf47a3e3e485cf40da6e71952316f78748695fa06bb70c15f466aa8291",
    "docs/design/assets/browser-receiver-edit.png": "855a6ff91f0035edc4f9595f4802de1a4a0b126f51acc4aa77e8fe14fc0e0552",
}

# Approved illustrations distributed with the plan editor.
REVIEWED_PLAN_COVERS = {
    "listening/static/plan-covers/1.jpg": "27ec0f0f32b2f5fce473a50188e2a8a59118578b523c595f5bd667dae0c10325",
    "listening/static/plan-covers/2.jpg": "df9ef04c96667aa33d0fc05bde1ef952705b18996b884858f2129d0e375bbebd",
    "listening/static/plan-covers/3.jpg": "f67765e214b7668e4d083e6f05f5c0e6d2c9526bef817ef763f78483383002a1",
    "listening/static/plan-covers/4.jpg": "18f0f109224c6df3465af208f1a553e116e081b3cde87baeaa83951c079b779e",
    "listening/static/plan-covers/5.jpg": "6b79a5d895baeeba5f6a86b20c919adf2c199d54c687e02576b45147f0f6e400",
    "listening/static/plan-covers/6.jpg": "51dd8cf9c5692fe65c670322efd7e5c81684a1409d6e177b28bab9a50a0195db",
    "listening/static/plan-covers/7.jpg": "e9fb9c4791cb2f13dd72be83f6a23aae0fe4e222635f5688ac18298986b0a0f1",
    "listening/static/plan-covers/8.jpg": "f9dcb26417b23b453b12b590e6218f88b0f2e500c1f856f66fce015f4b77f8d1",
    "listening/static/plan-covers/9.jpg": "f1e5883bf5f2d25868875fc8d0d0b0e98f37d0a7e0a5edb8b6ab83904441df9b",
    "listening/static/plan-covers/10.jpg": "589fa9eb792901cb5dd0326b31f39de7df9d63ef09011e09e6eb5d373a71b2ab",
    "listening/static/plan-covers/11.jpg": "4646b01325d2670df2800e2ad98355db9709a5bec0ec18e5527535ad8447fa36",
    "listening/static/plan-covers/12.jpg": "319d99175002df0ba1b14d0105d3e80d0f649e3f42751b367908db7a1f83c5fa",
    "listening/static/plan-covers/13.jpg": "3b8ea46893525cb9234a06cf186f09f47804691036b339d3a55a9462197a1963",
    "listening/static/plan-covers/14.jpg": "2ac99e8ef47b08f18f46bf1241abe7bc6a80f21af4ea03321280334752472004",
    "listening/static/plan-covers/15.jpg": "509f4865e0cfa2d05e1b709891b18bcca1a15c1bc422cd7fd173f7b14a743b22",
    "listening/static/plan-covers/16.jpg": "194b3aaf388e41725ae977fb8e2c6efb894fd11d5ca1e51aa12c5ba4c7c6cfac",
    "listening/static/plan-covers/17.jpg": "c1267b6531d0ce28a018306e4ad6c1af5a3ad5b78a8c626f2b820bcda8259d81",
    "listening/static/plan-covers/18.jpg": "8892ca0e75fc9e3cf595722cfda4acc9e4eff63be5ce5b770c5e3b7117337b05",
    "listening/static/plan-covers/19.jpg": "e7cd0f5207ddb41c8f0c1e98ecaff63d16ac7c480045c9de7237291e67663702",
    "listening/static/plan-covers/20.jpg": "645057b19e2779599e86f371abe6c305bd483b302db81a80d59d5e6a66f61a38",
    "listening/static/plan-covers/21.jpg": "8ef59dc0281f6d77fa4adf2915e0979c0b2b68dd5750f63c79e579e7dc45db44",
    "listening/static/plan-covers/22.jpg": "b26c061e5351b689b102f4db0530d686b1d9fb5f9210ef2d7a7738cf2f232c05",
    "listening/static/plan-covers/23.jpg": "82305b9d1665e736f10c48caf0983caefc306085fb384776807d868ab8535c5d",
    "listening/static/plan-covers/24.jpg": "74778ccb4b45db7a22010a9762a40017a1a917b8f1bd82fbf44bbac60388edd2",
    "listening/static/plan-covers/25.jpg": "3fd4a8dea1424d9fb91b5d5ebb72407033edf24ee944b1d9677c4b1bccaca094",
    "listening/static/plan-covers/26.jpg": "40b1b7a2026fcc40c565da12ad242771225a3c5d78165451bd8a07c9dd8f229d",
    "listening/static/plan-covers/27.jpg": "fa35236f43419d0c40339de5448f8060658627a39266dcc322e4c383100b2eca",
    "listening/static/plan-covers/28.jpg": "47c80778e2cc98d05fb62ad8758f579afb0236d176d4381b1cef43a988b4ef6c",
    "listening/static/plan-covers/29.jpg": "c41959282b0e34ae1b00dfefd6a2508d60c873dde505bd26bb890b1a236a0c89",
    "listening/static/plan-covers/30.jpg": "520e8f4cc1780dd9796cc8668930fb46c6013f0f44fc4b1ec2fafed10adf26fe",
    "listening/static/plan-covers/31.jpg": "b0dc1a3de4b4f22fec3a5d0d24b58c1e1f2f39ce2dcefe4e62c6765456a37a31",
    "listening/static/plan-covers/32.jpg": "6f21882e500f715f74f598b10797bc218feb230a484d6968996731f85ee57bf4",
}

# Original app-icon exports from the reviewed in-repo SVG; never arbitrary uploads.
REVIEWED_APP_ICONS = {
    "listening/static/icons/apple-touch-icon.png": "b48f82e7783e59966dd69c8c22d29294c540684aa40f86e5d0f4af43519e11d3",
    "listening/static/icons/favicon-16.png": "32703b1d2606126cfb5785359130b129206aa0320e6ef5e65ab8f3d71b48081c",
    "listening/static/icons/favicon-32.png": "90375dca7c7bb8264ab0ca695e92669dc30347a7985f5aa4c23bf11bd70d517c",
    "listening/static/icons/icon-192.png": "60dbdd2716840c6bdf639d93da4266831242ea578d43a4c10c26db7f8933921c",
    "listening/static/icons/icon-512.png": "b8a293cab549490e9c24934d8458a1faab88a61b10924e4a5acf0ef9152d4ca0",
}


# Generated from the six fixed application prompts, with no user recordings.
REVIEWED_ANNOUNCEMENTS = {
    "listening/static/announcements/en-complete.mp3": "c5ccda37e9aeb1659b69794310b48c11b52249432beed494787ad7ecd9f7b0d3",
    "listening/static/announcements/en-end.mp3": "73fb06f8de3ecbb578b8ac69bd8085a5efe3680f631f81ce6306485aae481911",
    "listening/static/announcements/en-start.mp3": "46da19e7608f44e242999a8585050af3899d1281b2504473ff1c6eb4260c462a",
    "listening/static/announcements/zh-complete.mp3": "1b11245295da59a8d338cdf45d175eff1968dab80c522ad4ea61c870f4c3f474",
    "listening/static/announcements/zh-end.mp3": "67f21aa2b6c302781761d007c71f801dee3ff4a625deb0a4f1faa98e98497cc4",
    "listening/static/announcements/zh-start.mp3": "7b1e98306aec31b95a79955d0cb1c20a97a1ceeb7b3a49b70c0c7489610199d2",
}

REVIEWED_HANDOUTS = {
    "docs/mac-family-trial.zh-CN.pdf": "3b8418fc022750a655132679af90f66755a143bb547dde331db4e95f00821cd7",
    "docs/mac-family-trial.en.pdf": "1d6cb228622bdfff9988b2dacf38d8635b4420cfc0e3a21d3aa1640cf6e447e9",
}


def source_files():
    result = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True)
    if result.returncode == 0:
        return [ROOT / item.decode() for item in result.stdout.split(b"\0") if item]
    files = []
    for directory, dirs, names in os.walk(ROOT):
        dirs[:] = [name for name in dirs if name not in SKIP and not name.endswith(".egg-info")]
        files.extend(Path(directory) / name for name in names)
    return files


def check():
    files = source_files()
    known = {path.resolve() for path in files}
    failures = []
    links = 0
    reviewed_images = REVIEWED_DOC_IMAGES | REVIEWED_APP_ICONS | REVIEWED_PLAN_COVERS
    for path in files:
        name = str(path.relative_to(ROOT))
        if path.name in PRIVATE_FILES or path.name.startswith(".session"):
            failures.append(name + ": private runtime file is in the source manifest")
            continue
        # Reviewed family handout, generated from the adjacent HTML guide.
        if name in REVIEWED_HANDOUTS:
            if hashlib.sha256(path.read_bytes()).hexdigest() != REVIEWED_HANDOUTS[name]:
                failures.append(name + ": revised PDF needs privacy/content review")
            continue
        if name in REVIEWED_ANNOUNCEMENTS:
            if hashlib.sha256(path.read_bytes()).hexdigest() != REVIEWED_ANNOUNCEMENTS[name]:
                failures.append(name + ": revised voice prompt needs review")
            continue
        if name in reviewed_images:
            data = path.read_bytes()
            signature = b"\xff\xd8\xff" if name in REVIEWED_PLAN_COVERS else b"\x89PNG\r\n\x1a\n"
            if not data.startswith(signature) or hashlib.sha256(data).hexdigest() != reviewed_images[name]:
                failures.append(name + ": reviewed image changed; privacy/content review required")
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            failures.append(name + ": unexpected binary file in public sources")
            continue
        for label, expression in PATTERNS.items():
            if expression.search(text):
                # Never print the matching value: a scanner report must itself
                # be safe to attach to a public issue or CI log.
                failures.append(name + ": " + label)
        if path.suffix == ".json":
            try:
                json.loads(text)
            except ValueError:
                failures.append(name + ": invalid JSON")
        if path.suffix == ".py":
            try:
                ast.parse(text, filename=name)
            except SyntaxError:
                failures.append(name + ": invalid Python syntax")
        if path.suffix != ".md":
            continue
        for raw in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
            target = raw.strip().split(' "', 1)[0].strip("<>")
            if not target or target.startswith("#") or urlsplit(target).scheme:
                continue
            local = unquote(target.split("#", 1)[0])
            resolved = (path.parent / local).resolve()
            links += 1
            if resolved not in known and not (resolved.is_dir() and any(resolved in item.parents for item in known)):
                failures.append(name + ": local link is missing from public sources: " + local)
    return {"pass": not failures, "files_checked": len(files), "local_links_checked": links,
            "failures": failures}


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    result = check()
    print(json.dumps(result, indent=2))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
