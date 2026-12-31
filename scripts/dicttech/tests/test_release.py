#!/usr/bin/env python3
"""Synthetic Git snapshots and adversarial Full role release archives; no builds."""
import copy
import hashlib
import importlib.util
import io
import json
import shutil
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('release', Path(__file__).resolve().parents[1]/'release.py')
r = importlib.util.module_from_spec(spec); spec.loader.exec_module(r)


class ImageMetadataTests(unittest.TestCase):
    def test_firmware_variant_follows_full_role(self):
        root = Path(__file__).resolve().parents[3]
        script = ('comma:=,\nempty:=\nspace:=$(empty) $(empty)\n'
                  'include include/image-commands.mk\n'
                  'show:\n\t@echo $(call metadata_json)\n')
        for full, role_ap, naoki_ap, expected in [
                ('y', 'y', '', 'ap'), ('y', '', 'y', 'router'),
                ('', '', 'y', 'ap'), ('', 'y', '', 'router')]:
            with self.subTest(full=full, role_ap=role_ap, naoki_ap=naoki_ap):
                result = subprocess.run(
                    ['make', '-s', '-f', '-', 'show', 'SUPPORTED_DEVICES=gemtek,xr1710g',
                     f'CONFIG_PACKAGE_xr1710g-full={full}',
                     f'CONFIG_XR1710G_DEFAULT_ROLE_AP={role_ap}',
                     f'CONFIG_PACKAGE_naoki66-ap-defaults={naoki_ap}'],
                    cwd=root, input=script, capture_output=True, text=True, check=True)
                metadata = json.loads(result.stdout)
                self.assertEqual(metadata['firmware_variant'], expected)
                self.assertEqual(metadata['supported_devices'], ['gemtek,xr1710g'])


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.repo = self.root/'repo'; self.repo.mkdir()
        r.git(self.repo,'init','-q','-b','fixture-main')
        for key,value in [('user.name','Fixture'),('user.email','fixture@example.invalid'),('commit.gpgsign','false'),('core.hooksPath','/dev/null')]:
            r.git(self.repo,'config',key,value)
        self.put('base','base\n'); self.base = self.commit('upstream')
        self.put('.gitignore','/.config\n/files\n')
        self.put('package/dicttech/xr1710g-full/Makefile','PKG_VERSION:=3.1.0_alpha1\n')
        self.put('configs/xr1710g-release.json',json.dumps({'schema_version':3,'version':'3.1.0-alpha.1','upstream_base':self.base}))
        self.put('configs/dicttech-feeds.conf','src-git --directory=theme glass https://example.invalid/theme.git^'+'d'*40+'\n')
        self.pin={'schema_version':1,'revision':'a'*40,'archive_sha256':hashlib.sha256(b'wrtix fixture').hexdigest()}
        self.put('configs/wrtix-source.json', json.dumps(self.pin))
        self.mesh_pin = {'schema_version': 1, 'revision': 'b' * 40,
                         'archive_sha256': hashlib.sha256(b'wrtmesh fixture').hexdigest()}
        self.put('configs/wrtmesh-source.json', json.dumps(self.mesh_pin))
        self.head = self.commit('Full release')
        self.tree=r.git(self.repo,'rev-parse','HEAD^{tree}')
        self.inputs=self.root/'inputs';self.inputs.mkdir()

    def put(self,name,data):
        p=self.repo/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(data)

    def commit(self,title):
        r.git(self.repo,'add','.');r.git(self.repo,'commit','-qm',title);return r.git(self.repo,'rev-parse','HEAD')

    def output(self): return self.root/'pair'

    def artifact(self,role, *, manifest='kernel - 6.18~abi\nwrtix-agent - 1.0.0-r1\n',
                 config='CONFIG_PACKAGE_wrtix-agent=y\n', audit_role=None, audit_device=None, audit_recovery=None,
                 device='xr1710g', update=None, extra=None, variant=None):
        folder=self.inputs/(role if device=='xr1710g' else f'{device}-{role}');folder.mkdir(exist_ok=True)
        d={k:v for k,v in r.plan(self.repo).items() if k!='feed_text'}
        d.update(schema_version=r.ARTIFACT_SCHEMA, flavor='full',role=role,device=device,
                 layout=r.DEVICES[device][0],
                 source_commit=self.head,source_tree=self.tree,
                 build_version=d['version']+'-'+self.head[:12],feed_lock_sha256='e'*64)
        if update:d.update(update)
        prefix=r.asset_prefix(d)
        board = r.board_id(device, d['layout'])
        profile = board.replace(',', '_', 1)
        image = f"immortalwrt-for-{device}-{d['build_version']}-airoha-an7581-{profile}-squashfs-sysupgrade.itb"
        image_data = f'image fixture {device} {role}'.encode()
        members={'source.json':json.dumps(d).encode(),image:image_data,
                 image.removesuffix('-squashfs-sysupgrade.itb')+'.manifest':manifest.encode(),
                 'config.buildinfo':(config+('CONFIG_XR1710G_DEFAULT_ROLE_AP=y\n' if role=='ap' else '# CONFIG_XR1710G_DEFAULT_ROLE_AP is not set\n')).encode(),
                 'feeds.buildinfo':('src-git glass https://example.invalid/theme.git^'+'d'*40+'\n'+'src-link wrtix /builder/'+role+'/source/tmp/wrtix-sources/'+self.pin['revision']+'\n'+
                                    'src-link wrtmesh /builder/'+role+'/source/tmp/wrtmesh-sources/'+self.mesh_pin['revision']+'\n').encode(),'version.buildinfo':b'fixed version\n',
                 'dicttech-wrtix-source.json':json.dumps(self.pin).encode(),
                 'dicttech-wrtix-source.tar':b'wrtix fixture',
                 'dicttech-wrtmesh-source.json':json.dumps(self.mesh_pin).encode(),
                 'dicttech-wrtmesh-source.tar':b'wrtmesh fixture',
                 'audit/image.rootfs.audit.json':json.dumps({'passed':True,'clean_image':{'network_role':audit_role or role}}).encode(),
                 'audit/'+image.removesuffix('.itb')+'.audit.json':json.dumps({
                     'passed':True, 'layout':d['layout'], 'compatible':[audit_device or board],
                     'role': role, 'boot_recovery_rootfs_checked': True,
                     'metadata': {'firmware_variant': variant or ('ap' if role == 'ap' else 'router')},
                     'boot_recovery': (device in ('w1700k', 'w1701k') or d['layout'] == 'legacy') if audit_recovery is None else audit_recovery,
                     'image_sha256':hashlib.sha256(image_data).hexdigest()}).encode()}
        if extra:members.update(extra)
        bundle=folder/(prefix+'.tar.gz')
        with tarfile.open(bundle,'w:gz')as a:
            for name,data in members.items():
                m=tarfile.TarInfo(name);m.size=len(data);a.addfile(m,io.BytesIO(data))
        download=folder/(prefix+'-sysupgrade.itb');download.write_bytes(members[image])
        source=folder/(prefix+'-source.tar.gz');source.write_bytes(b'git source fixture')
        d.update(passed=True,image=image,image_sha256=r.digest(download),bundle=bundle.name,
                 bundle_sha256=r.digest(bundle),source_archive=source.name,source_archive_sha256=r.digest(source))
        path=folder/(prefix+'.json');path.write_text(json.dumps(d));return path

    def pair(self,**kwargs):
        self.artifact('gateway');self.artifact('ap',**kwargs)

    def assemble(self, *, layouts=None, llvm_pin=None):
        r.assemble(self.inputs,self.output(),self.head,self.base,self.tree,
                   layouts=layouts or {'xr1710g': 'legacy'}, llvm_pin=llvm_pin)

    def test_both_roles_are_exact_same_source_without_moving_branches(self):
        before=r.git(self.repo,'show-ref')
        for role in r.ROLES:
            directory=self.root/role
            receipt=r.prepare(self.repo,directory,role,'legacy')
            self.assertEqual(receipt['source_commit'],self.head);self.assertEqual(receipt['source_tree'],self.tree)
            self.assertEqual(receipt['role'],role);self.assertEqual(receipt['flavor'],'full')
            self.assertEqual(receipt['schema_version'],r.ARTIFACT_SCHEMA);r.source_check(directory,receipt)
        self.assertEqual(r.git(self.repo,'show-ref'),before)

    def test_reject_mixed_llvm_inputs(self):
        self.artifact('ap', extra={'audit/image.llvm.audit.json': json.dumps(
            dict(passed=True, mode='prebuilt', toolchain={'version':'22.1.3'})).encode()})
        self.artifact('gateway', extra={'audit/image.llvm.audit.json': json.dumps(
            dict(passed=True, mode='source', toolchain={'version':'22.1.3'})).encode()})
        with self.assertRaisesRegex(ValueError, 'different LLVM inputs'):
            self.assemble()

    def test_failed_llvm_audit_is_rejected(self):
        self.pair(extra={'audit/image.llvm.audit.json': b'{"passed":false}'})
        with self.assertRaisesRegex(ValueError, 'Invalid LLVM audit'):
            self.assemble()

    def test_pinned_release_requires_llvm_audits(self):
        self.pair()
        pin = self.root/'llvm-bpf.json'
        pin.write_text('{"version":"22.1.3"}')
        with self.assertRaisesRegex(ValueError, 'Invalid LLVM audit'):
            self.assemble(llvm_pin=pin)

    def test_source_build_can_bypass_a_broken_llvm_pin(self):
        pin = self.root/'llvm-bpf.json'
        pin.write_text('broken')
        for role in ('ap', 'gateway'):
            self.artifact(role, extra={'audit/image.llvm.audit.json': json.dumps(
                dict(passed=True, mode='source', toolchain={'version': '22.1.3'})).encode()})
        self.assemble(llvm_pin=pin)

    def test_prebuilt_audits_must_match_release_pin(self):
        pin = self.root/'llvm-bpf.json'
        toolchain = {'version': '22.1.3', 'sha256': '1'*64}
        for role in ('ap', 'gateway'):
            self.artifact(role, extra={'audit/image.llvm.audit.json': json.dumps(
                dict(passed=True, mode='prebuilt', toolchain=toolchain)).encode()})
        pin.write_text(json.dumps(dict(toolchain, sha256='2'*64)))
        with self.assertRaisesRegex(ValueError, 'LLVM differs from release pin'):
            self.assemble(llvm_pin=pin)
        pin.write_text(json.dumps(toolchain))
        self.assemble(llvm_pin=pin)

    def test_wrong_firmware_variant_is_rejected(self):
        self.pair(variant='router')
        with self.assertRaisesRegex(ValueError, 'Firmware variant'):
            self.assemble()

    def test_gateway_without_recovery_is_rejected_on_a_supported_layout(self):
        self.artifact('gateway', audit_recovery=False)
        self.artifact('ap')
        with self.assertRaisesRegex(ValueError, 'boot recovery audit'):
            self.assemble()

    def test_retired_fixes_role_is_rejected(self):
        with self.assertRaises(ValueError):r.prepare(self.repo,self.root/'fixes','fixes','legacy')

    def test_dirty_and_rootfs_overlay_sources_are_rejected(self):
        self.put('untracked','private')
        with self.assertRaisesRegex(ValueError,'Commit'):r.plan(self.repo)
        (self.repo/'untracked').unlink();(self.repo/'files').mkdir()
        with self.assertRaisesRegex(ValueError,'overlays'):r.prepare(self.repo,self.root/'ap','ap','legacy')

    def test_checkout_and_receipt_tampering_are_rejected(self):
        out=self.root/'ap';d=r.prepare(self.repo,out,'ap','legacy')
        changed=copy.deepcopy(d);changed['source_commit']=self.base
        with self.assertRaisesRegex(ValueError,'source'):r.source_check(out,changed)
        (out/'source/base').write_text('modified')
        with self.assertRaisesRegex(ValueError,'files changed'):r.source_check(out,d)

    def test_old_lock_schema_rejected(self):
        self.put('configs/xr1710g-release.json',json.dumps({'schema_version':2,'version':'3.1.0-alpha.1','upstream_base':self.base,'fixes_commit':self.base}));self.commit('old schema')
        with self.assertRaisesRegex(ValueError,'lock'):r.plan(self.repo)

    def test_unpinned_feed_rejected(self):
        self.put('configs/dicttech-feeds.conf','src-git glass https://example.invalid/theme.git^main\n');self.commit('unpinned')
        with self.assertRaisesRegex(ValueError,'Unpinned'):r.plan(self.repo)

    def test_duplicate_feed_rejected(self):
        p=self.repo/'configs/dicttech-feeds.conf';p.write_text(p.read_text()*2);self.commit('duplicate')
        with self.assertRaisesRegex(ValueError,'Duplicate'):r.plan(self.repo)

    def test_marker_version_must_match_lock(self):
        self.put('package/dicttech/xr1710g-full/Makefile','PKG_VERSION:=3.0.0\n');self.commit('wrong marker')
        with self.assertRaisesRegex(ValueError,'version mismatch'):r.plan(self.repo)

    def test_version_mapping(self):
        for tag,expected in [('3.0.0','3.0.0'),('3.1.0-alpha.1','3.1.0_alpha1'),('3.1.0-beta.2','3.1.0_beta2'),('3.1.0-rc.3','3.1.0_rc3')]:self.assertEqual(r.package_version(tag),expected)
        for tag in ['3.0','3.0.0-alpha.0','3.0.0;echo secret','v3.0.0','20260229','20261131','20261301']:
            with self.assertRaises(ValueError):r.package_version(tag)
        self.assertEqual(r.release_tag('3.1.0-rc.3'), 'v3.1.0-rc.3')
        self.assertEqual(r.release_tag('20280229'), '20280229')

    def test_calendar_release_assembles_both_roles_with_dated_names(self):
        version = '20261122'
        self.put('configs/xr1710g-release.json', json.dumps(
            {'schema_version': 3, 'version': version, 'upstream_base': self.base}))
        self.put('package/dicttech/xr1710g-full/Makefile', f'PKG_VERSION:={version}\n')
        self.head = self.commit('Calendar release')
        self.tree = r.git(self.repo, 'rev-parse', 'HEAD^{tree}')
        self.pair()
        self.assemble()
        names = {path.name for path in self.output().iterdir()}
        for role in r.ROLES:
            self.assertIn(f'immortalwrt-xr1710g-{role}-legacy-{version}-{self.head[:12]}-sysupgrade.itb', names)
        self.assertEqual(len(names), 10)

    def test_pair_accepts_roles_and_writes_checked_public_assets(self):
        self.pair();self.assemble();x=json.loads((self.output()/'release-pair.json').read_text())
        self.assertEqual({d['role'] for d in x['variants']},set(r.ROLES));self.assertEqual(len(list(self.output().glob('*'))),10)
        subprocess.run(['sha256sum','--check','sha256sums'],cwd=self.output(),stdout=subprocess.DEVNULL,check=True)

    def test_gps_and_ble_exception_requires_the_complete_w1700k_package_set(self):
        gps = ['gpsd', 'gpsd-utils', 'luci-app-gps', 'luci-i18n-gps-zh-cn', 'libusb-1.0-0', 'ucode-mod-socket']
        ble = ['ble-gateway', 'luci-app-ble-gateway', 'luci-i18n-ble-gateway-zh-cn', 'libmosquitto-ssl', 'libcares']
        lines = [name + ' - 1' for name in gps + ble]
        for name in ble:
            with self.assertRaisesRegex(ValueError, 'missing BLE packages'):
                r.comparable_manifest('w1700k', [line for line in lines if line != name + ' - 1'])
        self.assertEqual(r.comparable_manifest('w1700k', lines), set())
        for name in gps:
            with self.assertRaisesRegex(ValueError, 'missing GPS packages'):
                r.comparable_manifest('w1700k', [line for line in lines if line != name + ' - 1'])
        for board in ('xr1710g', 'w1701k'):
            self.assertEqual(r.comparable_manifest(board, lines), {(name, '1') for name in gps + ble})

    def test_release_requires_all_devices_and_validates_each_role_pair(self):
        layouts = {'xr1710g': 'legacy', 'w1700k': 'ubi', 'w1701k': 'ubi'}
        common = 'kernel - 6.18~w1701kabi\nwrtix-agent - 1.0.0-r1\n'
        phy = 'kmod-phy-airoha-en8811h - 1.0.0-r1\n'
        self.pair()
        self.artifact('gateway', device='w1701k', manifest=common + phy)
        with self.assertRaisesRegex(ValueError, 'every release device'):
            self.assemble(layouts=layouts)
        self.artifact('ap', device='w1701k', manifest=common + phy,
                      audit_device='gemtek,xr1710g')
        with self.assertRaisesRegex(ValueError, 'Image device audit mismatched'):
            self.assemble(layouts=layouts)
        artifact = next((self.inputs/'w1701k-ap').glob('*.json'))
        artifact.with_suffix('.tar.gz').unlink()
        self.artifact('ap', device='w1701k', manifest=common + phy)
        with self.assertRaisesRegex(ValueError, 'every release device'):
            self.assemble(layouts=layouts)
        rtl = 'kmod-phy-realtek - 1.0\nrtl826x-firmware - 1.0\nrtl8261c-firmware - 1.0\n'
        gps = ''.join(f'{name} - 1.0\n' for name in sorted(r.GPS_PACKAGES | r.BLE_PACKAGES))
        self.artifact('gateway', device='w1700k', manifest=common + rtl + gps)
        with self.assertRaisesRegex(ValueError, 'every release device'):
            self.assemble(layouts=layouts)
        self.artifact('ap', device='w1700k', manifest=common + rtl + gps, audit_recovery=False)
        with self.assertRaisesRegex(ValueError, 'boot recovery audit'):
            self.assemble(layouts=layouts)
        self.artifact('ap', device='w1700k', manifest=common + rtl + gps)
        self.assemble(layouts=layouts)
        release = json.loads((self.output()/'release-pair.json').read_text())
        self.assertEqual(release['layouts'], layouts)
        self.assertEqual(len(list(self.output().glob('*-sysupgrade.itb'))), 6)
        self.assertEqual(len((self.output()/'sha256sums').read_text().splitlines()), 25)

    def test_two_consistent_roles_still_fail_if_a_device_loses_a_common_package(self):
        self.pair()
        for role in r.ROLES:
            self.artifact(role, device='w1701k', manifest='kernel - 6.18~w1701kabi\n')
        with self.assertRaisesRegex(ValueError, 'outside the hardware package exceptions'):
            self.assemble(layouts={'xr1710g': 'legacy', 'w1701k': 'ubi'})

    def test_missing_or_duplicate_role_rejected(self):
        self.artifact('gateway')
        with self.assertRaisesRegex(ValueError,'Both'):self.assemble()

    def test_duplicate_role_rejected(self):
        self.pair();shutil.copytree(self.inputs/'gateway',self.inputs/'duplicate')
        with self.assertRaisesRegex(ValueError,'Both'):self.assemble()

    def test_old_artifact_schema_and_retired_flavor_rejected(self):
        self.pair(update={'schema_version':3,'flavor':'fixes'})
        with self.assertRaisesRegex(ValueError,'different source'):self.assemble()

    def test_actual_feed_sources_must_match_pins_even_when_both_roles_agree(self):
        for change in ('revision', 'url', 'missing', 'duplicate', 'link-revision', 'link-path', 'extra'):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                feed = 'src-git glass https://example.invalid/theme.git^'+'d'*40+'\n'
                link = 'src-link wrtix /builder/source/tmp/wrtix-sources/'+self.pin['revision']+'\n'
                if change == 'revision': feed = feed.replace('d'*40, 'e'*40)
                elif change == 'url': feed = feed.replace('theme.git', 'other.git')
                elif change == 'missing': feed = ''
                elif change == 'duplicate': feed += feed
                elif change == 'link-revision': link = link.replace(self.pin['revision'], 'c'*40)
                elif change == 'link-path': link = 'src-link wrtix /arbitrary/local/source\n'
                elif change == 'extra': feed += 'src-git extra https://example.invalid/extra.git^'+'d'*40+'\n'
                link += 'src-link wrtmesh /builder/source/tmp/wrtmesh-sources/' + self.mesh_pin['revision'] + '\n'
                original = self.inputs; self.inputs = Path(tmp)
                try:
                    for role in r.ROLES: self.artifact(role, extra={'feeds.buildinfo': (feed+link).encode()})
                    with self.assertRaisesRegex(ValueError, 'actual feed'): self.assemble()
                finally:
                    self.inputs = original
                    if self.output().exists(): shutil.rmtree(self.output())

    def test_different_actual_feeds_rejected(self):
        self.pair(extra={'feeds.buildinfo':b'different actual revision'})
        with self.assertRaisesRegex(ValueError,'actual feed'):self.assemble()

    def test_different_packages_rejected(self):
        self.pair(manifest='wrtix-agent - 9.9.9-r1\n')
        with self.assertRaisesRegex(ValueError,'different packages'):self.assemble()

    def test_different_kernel_config_rejected(self):
        self.pair(config='CONFIG_PACKAGE_wrtix-agent=y\nCONFIG_KERNEL_DEBUG_INFO=y\n')
        with self.assertRaisesRegex(ValueError,'configuration'):self.assemble()

    def test_wrong_actual_rootfs_role_rejected(self):
        self.pair(audit_role='gateway')
        with self.assertRaisesRegex(ValueError,'role audit'):self.assemble()

    def test_wrong_source_rejected(self):
        self.pair(update={'source_commit':self.base})
        with self.assertRaisesRegex(ValueError,'different source'):self.assemble()

    def test_wrtix_pin_changes_rejected(self):
        self.pair(update={'wrtix_source':{**self.pin,'revision':'b'*40}})
        with self.assertRaisesRegex(ValueError,'wrtix source'):self.assemble()

    def test_wrtmesh_archive_and_pin_are_verified(self):
        self.pair(extra={'dicttech-wrtmesh-source.tar': b'tampered'})
        with self.assertRaisesRegex(ValueError, 'wrtmesh archive'):
            self.assemble()
        self.pair(update={'wrtmesh_source': {**self.mesh_pin, 'revision': 'c' * 40}})
        with self.assertRaisesRegex(ValueError, 'wrtmesh source'):
            self.assemble()

    def test_modified_bundle_rejected(self):
        self.pair();report=json.loads(next((self.inputs/'ap').glob('*.json')).read_text());bundle=self.inputs/'ap'/report['bundle'];bundle.write_bytes(b'tamper')
        with self.assertRaisesRegex(ValueError,'Bundle changed'):self.assemble()

    def test_modified_download_rejected(self):
        self.pair();next((self.inputs/'ap').glob('*.itb')).write_bytes(b'tamper')
        with self.assertRaisesRegex(ValueError,'Download image'):self.assemble()

    def test_private_or_unsafe_archive_member_rejected(self):
        self.pair(extra={'private/password.txt':b'synthetic'})
        with self.assertRaisesRegex(ValueError,'Non-public'):self.assemble()

    def test_traversal_member_rejected(self):
        self.pair(extra={'../outside':b'synthetic'})
        with self.assertRaisesRegex(ValueError,'Unsafe'):self.assemble()

    def test_notes_require_complete_new_schema_pair(self):
        self.pair();self.assemble();template=self.root/'notes';template.write_text('Public notes\n');out=self.root/'notes.md'
        r.generate_notes(self.output()/'release-pair.json',out,template)
        text=out.read_text();self.assertIn('gateway／ap',text);self.assertNotIn('fixes',text)
        x=json.loads((self.output()/'release-pair.json').read_text());x['variants'].pop();(self.output()/'release-pair.json').write_text(json.dumps(x))
        with self.assertRaisesRegex(ValueError,'both Full roles'):r.generate_notes(self.output()/'release-pair.json',self.root/'bad.md',template)


if __name__=='__main__':unittest.main()
