import hashlib
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from desktop import local_tasks
from integrity import side,retain,archive_for_retry,read_warning,zip_status
from transfer import transfer,InvalidDownload
from library_tasks import completed


class IntegrityTests(unittest.TestCase):
    def test_retention(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            target=root/'0123456789-example.zip'
            payload=root/'payload.zip'
            with zipfile.ZipFile(payload,'w') as z:
                z.writestr('demo.txt','payload')
            raw=payload.read_bytes()
            def data(session,url,headers,start,end,size,tag=None,progress=None,probe=None):
                if progress:
                    progress(end-start+1)
                return raw[start:end+1],'example'
            with patch('transfer.read_range',side_effect=data):
                with self.assertRaisesRegex(InvalidDownload,'MD5'):
                    transfer('',{},target,len(raw),'key','0'*32,1)
            warning=read_warning(target)
            self.assertEqual(warning['actual'],hashlib.md5(raw).hexdigest())
            self.assertIn('通过',warning['archive'])
            self.assertFalse(warning['complete'])
            self.assertEqual(local_tasks(root)[0]['warning'],warning)
            self.assertFalse(completed(root))
            copy=retain(target,warning)
            self.assertEqual(copy.read_bytes(),raw)
            self.assertEqual(retain(target,warning),copy)
            copy.write_bytes(b'existing')
            other=retain(target,warning)
            self.assertEqual(copy.read_bytes(),b'existing')
            self.assertEqual(other.read_bytes(),raw)
            backup=archive_for_retry(target,warning)
            self.assertEqual((backup/side(target,'.part').name).read_bytes(),raw)
            self.assertFalse(local_tasks(root))
            self.assertEqual(other.read_bytes(),raw)

    def test_crc_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'broken.zip'
            with zipfile.ZipFile(path,'w') as z:
                z.writestr('demo.txt',b'ABC123')
            path.write_bytes(path.read_bytes().replace(b'ABC123',b'ABC124'))
            self.assertIn('失败',zip_status(path))

    def test_or_rule(self):
        from transfer import valid_crc
        from fastcrc import crc64
        import json
        content=b'123456789'
        md5=hashlib.md5(content).hexdigest()
        good=str(0x995DC9BBDF1939FA)
        self.assertEqual(str(crc64.xz(content)),good)
        for bad in ('-1',str(2**64),'abc',''):
            self.assertIsNone(valid_crc(bad))
        for expected,storage,ok in [(md5,'0',True),('0'*32,good,True),
                                    ('',good,True),('','0',False),('0'*32,'0',False),
                                    (md5,good,True),('',None,True)]:
            with self.subTest(expected=expected,storage=storage),tempfile.TemporaryDirectory() as temp:
                target=Path(temp)/'0123456789-item.bin'
                def fetch(session,url,headers,start,end,size,tag=None,progress=None,probe=None):
                    if probe is not None:
                        probe['crc']=storage
                    return content[start:end+1],'stable'
                with patch('transfer.read_range',side_effect=fetch):
                    args=('',{},target,len(content),'key',expected,1)
                    if ok:
                        self.assertTrue(transfer(*args))
                    else:
                        with self.assertRaises(InvalidDownload):
                            transfer(*args)
                stats=json.loads(side(target,'.stats.json').read_text(encoding='utf8'))
                self.assertEqual(target.exists(),ok)
                self.assertEqual(stats['complete'],ok)
                self.assertEqual(stats['md5_verified'],expected==md5)
                self.assertEqual(stats['crc64_verified'],storage==good)
                self.assertEqual(bool(completed(target.parent)),ok)
                if ok and storage and expected and (storage!=good or expected!=md5):
                    self.assertIn('不符',completed(target.parent)[0]['verification_note'])

    def test_head_requires_matching_version(self):
        import asyncio
        from unittest.mock import MagicMock
        from transfer import head_crc
        session=MagicMock()
        response=session.head.return_value.__aenter__.return_value
        response.status=200
        response.content_length=10
        response.headers={'ETag':'v1','x-oss-hash-crc64ecma':'42'}
        for tag,expected in [('v1','42'),('v2',None)]:
            self.assertEqual(asyncio.run(head_crc(session,'https://example.org',{},10,tag)),expected)
