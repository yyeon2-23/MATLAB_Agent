import json
import pytest
from training.data import group_split,completion_example,approved_rows

def test_group_variants_share_split():assert group_split('same-original')==group_split('same-original')
def test_unapproved_data_rejected(tmp_path):
    p=tmp_path/'d.jsonl';p.write_text(json.dumps({'review_status':'pending','training_allowed':True}),encoding='utf-8')
    with pytest.raises(ValueError):approved_rows(p)
def test_completion_mask_and_no_truncation():
    class T:
        def apply_chat_template(self,*a,**kw):return [1,2,3]
        def encode(self,*a,**kw):return [4,5]
    row={'messages':[],'answer':{}}
    assert completion_example(T(),row,5)['labels']==[-100,-100,-100,4,5]
    with pytest.raises(ValueError):completion_example(T(),row,4)
