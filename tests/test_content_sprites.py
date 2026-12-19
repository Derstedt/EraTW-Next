"""Original neutral sprite/animation fixtures; no third-party art or game text."""
from __future__ import annotations
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools.authoring.document import AuthoringError, SourceDocument
from tools.content.readers import records, resource_records
from tools.content.source import Bundle
from tools.content.pck import Pck
from tools.content.sprite_assets import definitions, page, SpriteReader, digest, geometry, tables
from tools.content.sprites import export, main
from test_content_backdrops import pack, texture

HAS_PILLOW = importlib.util.find_spec("PIL") is not None


class DescriptorTests(unittest.TestCase):
    def test_shared_reader_preserves_legacy_rows_and_spans(self):
        for text, suffix in [
            ("; note\nThing,atlas.png,1,2,3,4,-2,5\n;Other,atlas.png,0,0,1,1\n", ".csv"),
            ('<sprites><i name="Thing" src="a.png" param="1,2,3,4,-2,5"/></sprites>', ".xml")
        ]:
            doc = SourceDocument.load(text.encode())
            self.assertEqual(list(records("resources/example"+suffix, doc)),
                             list(resource_records("resources/example"+suffix, doc)))

    def test_numeric_geometry_preserves_offsets_scale_and_unknown_tail(self):
        row = {"data": {"parameters": ["1","2","3","4","-5","6","70","9","10","extension"]}}
        result = geometry(row, (20, 30), False)
        self.assertEqual([1, 2, 3, 4], result["rect"])
        self.assertEqual([-5, 6], result["offset"])
        self.assertEqual([9, 10], result["destination_size"])
        self.assertIn("uninterpreted-trailing-fields-preserved", result["notes"])
        result = geometry(row, (20, 30), True)
        self.assertEqual(70, result["duration_ms"])
        self.assertEqual([3, 4], result["destination_size"])

    def test_fixed_loader_defaults_are_explicit_not_guessed(self):
        row = {"data": {"parameters": ["","", "", "", "", "", "200"]}}
        result = geometry(row, (8, 6), True)
        self.assertEqual([0, 0, 8, 6], result["rect"])
        self.assertEqual([0, 0], result["offset"])
        self.assertEqual(200, result["duration_ms"])
        self.assertEqual(2, len(result["notes"]))

    def test_empty_trailing_delay_does_not_reject_static_sprite(self):
        params=["0","0","2","2","-3","4",""]
        row={"data":{"parameters":params}}
        info=geometry(row,(4,2),False)
        self.assertEqual([-3,4],info["offset"])
        self.assertIsNone(info["duration_ms"])
        self.assertIn("unparsed-delay-field-unused-by-static-sprite",info["notes"])
        with self.assertRaises(AuthoringError):geometry(row,(4,2),True)

    def test_invalid_dimensions_delay_and_request_types_fail(self):
        for params in (["0","0","0","4"], ["0","0","3","4","0","0","0"],
                       ["0","0","3","4","0","0","1_2"]):
            with self.assertRaises(AuthoringError):
                geometry({"data":{"parameters":params}}, (10,10), True)
        for args in ({"after": True}, {"limit": 0}, {"after": -1}):
            with self.assertRaises(AuthoringError):
                page({"items":[]}, **args)


@unittest.skipUnless(HAS_PILLOW, "Pinned Pillow runs in content asset CI.")
class SpriteTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.Image = Image
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.game = self.root / "game"
        for folder in ("ERB", "CSV", "resources"):
            (self.game/folder).mkdir(parents=True)
        (self.game/"ERB/main.erb").write_text("@TEST\nPRINTL Neutral\n", encoding="utf-8")
        (self.game/"CSV/Train.csv").write_text("300,Talk\n", encoding="utf-8")
        self.desc = "resources/图层.csv"
        self.csv = "base,atlas.png,0,0,2,2,-1,0\nface,atlas.png,2,0,2,2,0,1\n"
        (self.game/self.desc).write_text(self.csv, encoding="utf-8")
        with Image.new("RGBA", (4,2)) as image:
            image.putdata([(255,0,0,255), (255,0,0,255), (0,0,255,128), (0,0,255,128)]*2)
            out=io.BytesIO(); image.save(out, format="PNG")
            self.png=out.getvalue()
        (self.game/"resources/atlas.png").write_bytes(self.png)
        self.pck_path=self.root/"data.exe"
        self.pck_desc="assets/layers/图层.csv"
        self.remap=b'[remap]\ntype="CompressedTexture2D"\npath="res://.godot/atlas.ctex"\n'
        self.make_pck()
        self.era=Bundle(self.game)
        self.sandbox=Pck(self.pck_path)
        self.sources={"era":self.era,"sandbox":self.sandbox}
        self.output=self.root/"output"

    def tearDown(self):
        self.era.close()
        self.sandbox.close()
        self.tmp.cleanup()

    def make_pck(self, extra=b""):
        pack(self.pck_path, [(self.pck_desc,self.csv.encode()),
                             ("assets/layers/atlas.png.import",self.remap+extra),
                             (".godot/atlas.ctex",texture(self.png,4,2))])

    def reopen(self):
        self.era.close()
        self.era=Bundle(self.game)
        self.sources["era"]=self.era

    def select(self, entry=0, source="era", descriptor=None, **options):
        descriptor = descriptor or (self.desc if source=="era" else self.pck_desc)
        with SpriteReader(self.sources) as reader:
            info=reader.inspect(source,descriptor,entry,**options)
            reader.verify()
        return {"source":source,"descriptor":descriptor,"entry":entry,
                "revision":info["revision"],**options}

    def manifest(self):
        return json.loads((self.output/"sprites.json").read_text("utf-8"))

    def test_two_sources_keep_raw_slices_offsets_and_dependencies(self):
        choices={"base":self.select(),"other":self.select(source="sandbox")}
        result=export(self.sources,{"sprites":choices},self.output)
        m=self.manifest()
        self.assertEqual(2,result["frames"])
        self.assertEqual(1,result["images"])
        self.assertEqual([-1,0],m["sprites"]["base"]["frames"][0]["offset"])
        self.assertEqual(3,len(m["sprites"]["other"]["dependencies"]))
        self.assertFalse(m["redistribution_authorized"])
        f=m["sprites"]["base"]["frames"][0]
        with self.Image.open(self.output/f["file"]) as image:
            self.assertEqual((2,2),image.size)
            self.assertEqual([(255,0,0,255)]*4,list(image.getdata()))

    def test_alpha_composite_has_independent_golden_pixels_and_signed_origin(self):
        plan={"sprites":{"base":self.select(),"face":self.select(1)},
              "previews":{"person":{"layers":[{"sprite":"base"},{"sprite":"face"}]}}}
        export(self.sources,plan,self.output)
        preview=self.manifest()["previews"]["person"]
        self.assertEqual([-1,0],preview["origin"])
        self.assertEqual([3,3],preview["size"])
        with self.Image.open(self.output/preview["file"]) as image:
            self.assertEqual((127,0,128,255),image.getpixel((1,1)))
            self.assertEqual((0,0,255,128),image.getpixel((2,2)))
            self.assertEqual((0,0,0,0),image.getpixel((0,2)))
        plan["previews"]["person"]["layers"].reverse()
        export(self.sources,plan,self.root/"reverse")
        m=json.loads((self.root/"reverse/sprites.json").read_text())
        with self.Image.open(self.root/"reverse"/m["previews"]["person"]["file"]) as image:
            self.assertEqual((255,0,0,255),image.getpixel((1,1)))

    def test_animation_keeps_all_frames_durations_canvas_and_explicit_preview_frame(self):
        text=("walk,ANIME,5,6\nwalk,atlas.png,0,0,2,2,-1,0,25\n"
              "walk,atlas.png,0,0,2,2,0,1,75\nother,atlas.png\n"
              "walk,ANIME,2,2\nwalk,atlas.png,2,0,2,2,0,0,60\n")
        (self.game/self.desc).write_text(text)
        plan={"sprites":{"walk":self.select()}, "previews":{"frame":{"layers":[{"sprite":"walk"}]}}}
        with self.assertRaises(AuthoringError): export(self.sources,plan,self.output)
        self.assertFalse(self.output.exists())
        plan["previews"]["frame"]["layers"][0]["frame"]=1
        result=export(self.sources,plan,self.output)
        info=self.manifest()["sprites"]["walk"]
        self.assertEqual([5,6],info["canvas"])
        self.assertEqual([25,75],[f["duration_ms"] for f in info["frames"]])
        self.assertEqual(2,result["frames"])
        self.assertEqual(info["frames"][0]["file"],info["frames"][1]["file"])
        self.assertEqual(3,len(definitions(self.era,self.desc)["items"]))

    def test_xml_animation_static_and_duplicates_use_element_identity(self):
        path="resources/map.xml"
        (self.game/path).write_text('<sprites><a name="x" width="7" height="8">'
            '<f src="atlas.png" param="0,0,2,2,-2,3,20"/>'
            '<f src="atlas.png" param="2,0,2,2,1,2,40"/></a>'
            '<i name="x" src="atlas.png" param="0,0,1,1"/></sprites>')
        self.reopen()
        value=definitions(self.era,path)
        self.assertEqual(2,len(value["items"]))
        export(self.sources,{"sprites":{"a":self.select(descriptor=path),
                                        "b":self.select(1,descriptor=path)}},self.output)
        info=self.manifest()["sprites"]["a"]
        self.assertEqual([20,40],[f["duration_ms"] for f in info["frames"]])
        self.assertEqual("element-index-not-source-line",info["record"]["data"]["locator"])

    def test_pagination_preserves_optional_duplicate_entries(self):
        text="dup,atlas.png\n;dup,atlas.png,0,0,1,1\n; comment\nDup,atlas.png,2,0,2,2\n"
        (self.game/self.desc).write_text(text)
        value=definitions(self.era,self.desc)
        items=[]; cursor=0
        while True:
            result=page(value,after=cursor,limit=1,expected_revision=value["descriptor_revision"])
            items+=result["items"];cursor=result["next_after"]
            if cursor is None:break
        self.assertEqual([0,1,2],[i["entry"] for i in items])
        self.assertEqual([False,True,False],[i["optional"] for i in items])

    def test_changed_descriptor_rejects_old_page_and_inspect_ordinal(self):
        value=definitions(self.era,self.desc)
        revision=value["descriptor_revision"]
        with self.assertRaises(AuthoringError):page(value,after=1,limit=1)
        (self.game/self.desc).write_text(self.csv.replace("base","item"))
        newer=definitions(self.era,self.desc)
        with self.assertRaises(AuthoringError):
            page(newer,after=1,limit=1,expected_revision=revision)
        with SpriteReader(self.sources) as reader,self.assertRaises(AuthoringError):
            reader.inspect("era",self.desc,0,descriptor_revision=revision)

    def test_table_discovery_and_reproducible_audit_keep_failure_denominator(self):
        from tools.content.benchmark_sprites import audit, main as audit_main
        self.assertEqual([self.desc],tables(self.era)["paths"])
        self.assertEqual([self.pck_desc],tables(self.sandbox)["paths"])
        value=audit(self.sources)
        self.assertEqual(2,value["sources"]["era"]["strict_decoded_definitions"])
        self.assertEqual([],value["failures"])
        (self.game/self.desc).write_text(self.csv+"missing,not-here.png,0,0,1,1\n")
        with patch("sys.stdout",new=io.StringIO()):
            result=audit_main(["--era",str(self.game),"--output",str(self.root/"audit")])
        self.assertEqual(1,result)
        report=json.loads((self.root/"audit/audit.json").read_text())
        self.assertEqual(3,report["sources"]["era"]["definitions"])
        self.assertEqual(1,report["sources"]["era"]["strict_failures"])
        self.assertNotIn(self.desc,json.dumps(report["failures"]))
        self.assertNotIn("not-here",json.dumps(report["failures"]))

    def test_optional_animation_interleaving_does_not_steal_declared_frames(self):
        text="main,ANIME,2,2\n;alt,ANIME,2,2\nmain,atlas.png,0,0,2,2,0,0,20\n;alt,atlas.png,2,0,2,2,0,0,40\n"
        (self.game/self.desc).write_text(text)
        value=definitions(self.era,self.desc)
        self.assertEqual([1,1],[len(i["frames"]) for i in value["items"]])
        self.assertEqual(["main","alt"],[i["frames"][0]["name"] for i in value["items"]])

    def test_cp932_and_utf16_preserve_byte_locations_without_guessing(self):
        text="; 中性\n層,atlas.png,0,0,2,2\n"
        (self.game/self.desc).write_bytes(text.encode("cp932"))
        with self.assertRaises(AuthoringError): definitions(self.era,self.desc)
        choice=self.select(encoding="cp932")
        export(self.sources,{"sprites":{"x":choice}},self.output)
        info=self.manifest()["sprites"]["x"]
        self.assertEqual(len("; 中性\n".encode("cp932")),info["record"]["start"])
        (self.game/self.desc).write_bytes(text.encode("utf-16"))
        value=definitions(self.era,self.desc)
        self.assertEqual("utf-16-le",value["encoding"])

    def test_negative_crop_requires_explicit_padding_without_clamping(self):
        (self.game/self.desc).write_text("x,atlas.png,-1,-1,3,3,-4,5\n")
        with self.assertRaises(AuthoringError): self.select()
        choice=self.select(bounds="transparent-pad")
        export(self.sources,{"sprites":{"x":choice}},self.output)
        frame=self.manifest()["sprites"]["x"]["frames"][0]
        self.assertTrue(frame["outside_atlas"])
        self.assertEqual([-1,-1,3,3],frame["rect"])
        with self.Image.open(self.output/frame["file"]) as image:
            self.assertEqual((0,0,0,0),image.getpixel((0,0)))
            self.assertEqual((255,0,0,255),image.getpixel((1,1)))

    def test_destination_scaling_requires_explicit_sampling(self):
        (self.game/self.desc).write_text("x,atlas.png,0,0,2,2,0,0,30,4,6\n")
        plan={"sprites":{"x":self.select()},"previews":{"p":{"layers":[{"sprite":"x"}]}}}
        with self.assertRaises(AuthoringError): export(self.sources,plan,self.output)
        plan["previews"]["p"]["sampling"]="nearest"
        export(self.sources,plan,self.output)
        m=self.manifest()
        self.assertEqual([4,6],m["previews"]["p"]["size"])
        self.assertEqual([2,2],m["sprites"]["x"]["frames"][0]["rect"][2:])

    def test_large_declared_canvas_is_metadata_until_preview_allocation(self):
        (self.game/self.desc).write_text("a,ANIME,100000,100000\na,atlas.png,0,0,2,2,0,0,20\n")
        choice=self.select()
        plan={"sprites":{"x":choice}}
        export(self.sources,plan,self.output,max_pixels=10)
        self.assertEqual([100000,100000],self.manifest()["sprites"]["x"]["canvas"])
        plan["previews"]={"p":{"layers":[{"sprite":"x","frame":0}]}}
        with self.assertRaises(AuthoringError):
            export(self.sources,plan,self.root/"large-preview",max_pixels=10)

    def test_explicit_budget_does_not_downsample_or_drop_layers(self):
        plan={"sprites":{"x":self.select()},"previews":{"p":{"layers":[{"sprite":"x","translate":[100,100]}]}}}
        with self.assertRaises(AuthoringError): export(self.sources,plan,self.output,max_pixels=20)
        self.assertFalse(self.output.exists())
        export(self.sources,plan,self.output,max_pixels=20000)
        self.assertEqual(1,len(self.manifest()["previews"]["p"]["layers"]))

    def test_stale_descriptor_same_size_and_mtime_fails(self):
        choice=self.select()
        path=self.game/self.desc
        previous=path.stat()
        path.write_text(self.csv.replace("base","item"))
        os.utime(path,ns=(previous.st_atime_ns,previous.st_mtime_ns))
        with self.assertRaises(AuthoringError): export(self.sources,{"sprites":{"x":choice}},self.output)
        self.assertFalse(self.output.exists())

    def test_stale_atlas_and_import_fail_without_output(self):
        choice=self.select()
        with self.Image.new("RGBA",(4,2),(10,20,30,255)) as image:
            image.save(self.game/"resources/atlas.png")
        with self.assertRaises(AuthoringError): export(self.sources,{"sprites":{"x":choice}},self.output)
        choice=self.select(source="sandbox")
        self.sandbox.close();self.make_pck(b"; changed\n")
        self.sandbox=Pck(self.pck_path);self.sources["sandbox"]=self.sandbox
        with self.assertRaises(AuthoringError): export(self.sources,{"sprites":{"x":choice}},self.output)
        self.assertFalse(self.output.exists())

    def test_final_verification_detects_write_after_decode(self):
        from tools.content import sprites
        choice=self.select();real=sprites._emit
        def mutate(*args):
            result=real(*args)
            (self.game/self.desc).write_text(self.csv.replace("base","item"))
            return result
        with patch.object(sprites,"_emit",side_effect=mutate),self.assertRaises(AuthoringError):
            export(self.sources,{"sprites":{"x":choice}},self.output)
        self.assertFalse(self.output.exists())

    def test_same_atlas_decoded_once_and_source_bytes_unchanged(self):
        from tools.content import sprite_assets
        plan={"sprites":{"x":self.select(),"y":self.select(1),"z":self.select()}}
        before=(self.game/"resources/atlas.png").read_bytes()
        with patch.object(sprite_assets,"load_asset",wraps=sprite_assets.load_asset) as load:
            result=export(self.sources,plan,self.output)
        self.assertEqual(1,load.call_count)
        self.assertEqual(2,result["images"])
        self.assertEqual(before,(self.game/"resources/atlas.png").read_bytes())

    def test_bad_later_selection_or_publish_failure_leaves_no_partial_entry(self):
        good=self.select();bad={**good,"entry":999}
        for choices in ({"x":good,"y":bad}, {"x":good}):
            with patch("tools.content.sprites.publish_new",side_effect=OSError("injected")),self.assertRaises((OSError,AuthoringError)):
                export(self.sources,{"sprites":choices},self.output)
            self.assertFalse(self.output.exists())

    def test_export_reports_bad_sprites_and_independent_bad_preview(self):
        valid = self.select()
        plan = {"sprites": {"ready": valid, "stale": {**valid, "revision": "old"},
                            "bad-entry": {**valid, "entry": 999}},
                "previews": {"bad-frame": {"layers": [{"sprite": "ready", "frame": 999}]}}}
        with self.assertRaises(AuthoringError) as caught:
            export(self.sources, plan, self.output)
        self.assertEqual([("sprite", "stale"), ("sprite", "bad-entry"), ("preview", "bad-frame")],
                         [(item["kind"], item["name"]) for item in caught.exception.details["failures"]])
        self.assertFalse(self.output.exists())

    def test_existing_racing_destination_is_not_clobbered(self):
        from tools.content.sprites import publish_new
        plan={"sprites":{"x":self.select()}}
        self.output.mkdir();(self.output/"keep").write_text("original")
        with self.assertRaises(AuthoringError):export(self.sources,plan,self.output)
        self.assertEqual("original",(self.output/"keep").read_text())
        (self.output/"keep").unlink();self.output.rmdir()
        def race(source,destination):
            destination.mkdir();(destination/"keep").write_text("competitor")
            return publish_new(source,destination)
        with patch("tools.content.sprites.publish_new",side_effect=race),self.assertRaises(OSError):
            export(self.sources,plan,self.output)
        self.assertEqual(["keep"],[p.name for p in self.output.iterdir()])

    def test_export_inside_source_rejected(self):
        with self.assertRaises(AuthoringError):
            export(self.sources,{"sprites":{"x":self.select()}},self.game/"derived")

    def test_invalid_requests_do_not_crash_cli_or_publish(self):
        choice=self.select()
        for key,value in [("source",[]),("entry",True),("bounds",[]),("descriptor",{}),("encoding",[])]:
            with self.subTest(key=key),self.assertRaises(AuthoringError):
                export(self.sources,{"sprites":{"x":{**choice,key:value}}},self.output)
            self.assertFalse(self.output.exists())
        with patch("sys.stdout",new=io.StringIO()) as out:
            code=main(["--era",str(self.game),"inspect","--source","era",
                       "--descriptor",self.desc,"--entry","999"])
        self.assertEqual(2,code)
        self.assertFalse(json.loads(out.getvalue())["ok"])

    def test_missing_unsafe_and_ambiguous_reference_not_guessed(self):
        for target in ("missing.png","../../escape.png"):
            (self.game/self.desc).write_text(f"x,{target},0,0,2,2\n")
            with self.assertRaises(AuthoringError):self.select()
        # ZIP preserves distinct case spellings on Windows too.
        archive=self.root/"ambiguous.zip"
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("ERB/main.erb","@TEST\nPRINTL Neutral\n")
            z.writestr("CSV/Train.csv","300,Talk\n")
            z.writestr("resources/atlas.png",self.png)
            z.writestr("resources/Atlas.png",self.png)
            z.writestr(self.desc,"x,ATLAS.PNG,0,0,2,2\n")
        with Bundle(archive) as bundle,SpriteReader({"era":bundle}) as reader:
            with self.assertRaises(AuthoringError):reader.inspect("era",self.desc,0)

    def test_unique_case_reference_is_recorded(self):
        (self.game/self.desc).write_text("x,ATLAS.PNG,0,0,2,2\n")
        choice=self.select()
        export(self.sources,{"sprites":{"x":choice}},self.output)
        self.assertEqual("case_mismatch",self.manifest()["sprites"]["x"]["frames"][0]["resolution"])

    def test_bad_image_and_empty_animation_remain_failures(self):
        (self.game/"resources/atlas.png").write_bytes(b"not-an-image")
        with self.assertRaises(AuthoringError):self.select()
        (self.game/self.desc).write_text("x,ANIME,2,2\n")
        with self.assertRaises(AuthoringError):self.select()

    def test_directory_and_zip_have_same_sprite_revision(self):
        choice=self.select()
        path=self.root/"game.zip"
        with zipfile.ZipFile(path,"w") as z:
            for p in self.game.rglob("*"):
                if p.is_file(): z.write(p,"game/"+p.relative_to(self.game).as_posix())
        with Bundle(path) as bundle,SpriteReader({"era":bundle}) as reader:
            self.assertEqual(choice["revision"],reader.inspect("era",self.desc,0)["revision"])

    def test_cli_and_two_process_publishers_leave_one_complete_package(self):
        selection=self.root/"selection.json"
        selection.write_text(json.dumps({"sprites":{"x":self.select(),"y":self.select(1)}}),encoding="utf-8")
        args=[sys.executable,"-m","tools.content.sprites","--era",str(self.game),
              "export","--selection",str(selection),"--output",str(self.output)]
        processes=[subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.PIPE) for _ in range(2)]
        outputs=[p.communicate(timeout=20) for p in processes]
        self.assertEqual([0,2],sorted(p.returncode for p in processes))
        self.assertTrue(all(not err for _,err in outputs))
        self.assertEqual(2,len(self.manifest()["sprites"]))
        for p,(out,_) in zip(processes,outputs):
            self.assertEqual(p.returncode==0,json.loads(out)["ok"])


if __name__=="__main__":
    unittest.main()
