"""Result variables named in prose, and diagnostics that name the correct alternative. Generic fixtures only."""
import pytest
from matlab_agent import api_facts
from matlab_agent.validation import named_outputs,validate
from matlab_agent.data_contracts import check as check_data

needs_db=pytest.mark.skipif(not api_facts.DB.exists(),reason='installed reference database missing')


def answer(code):
    return dict(status='ready',code=code,missing_context=[],source_ids=[],notes=[])


@needs_db
def test_names_follow_result_verbs_and_destinations():
    assert named_outputs('Return widthsMm and the total as grandTotal.')==['widthsMm','grandTotal']
    assert named_outputs('Store the rescaled matrix in scaledGrid, then plot it.')==['scaledGrid']
    assert named_outputs('Create opts with adam and 3 epochs.')==['opts']


@needs_db
def test_prose_nouns_and_existing_inputs_are_not_outputs():
    assert named_outputs('Prepare the data as follows. Create datastores (2).')==[]
    assert named_outputs('Make a 2-by-1 string column of parts.')==[]
    assert named_outputs('Change the number of output classes by editing the head.')==[]
    assert named_outputs('Return speeds.',prior='speeds = [1 2];')==[]
    assert named_outputs('Evaluation interface (required output variable names): alpha, beta.')==[]


@needs_db
def test_missing_named_output_is_reported_only_without_an_explicit_interface():
    assert any('widthsMm' in e for e in validate(answer('widths = [1 2];'),'Return widthsMm as a row vector.',[],'R2026a'))
    assert not any('widthsMm' in e for e in validate(answer('widthsMm = [1 2];'),'Return widthsMm as a row vector.',[],'R2026a'))
    explicit='Return widthsMm.\nEvaluation interface (required output variable names): widths.'
    assert not any('widthsMm' in e for e in validate(answer('widths = [1 2];'),explicit,[],'R2026a'))


def test_categorical_member_diagnostic_names_the_alternative():
    found=check_data('n = y.Categories;','Count the classes.','y = categorical(["a";"b";"a"]);')
    assert any('categories(y)' in e and 'countcats(y)' in e for e in found)
