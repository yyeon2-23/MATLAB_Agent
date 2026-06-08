"""General MATLAB conventions (case, tables, naming, axes text): generic fixtures only."""
import pytest
from matlab_agent import api_facts
from matlab_agent.coding_contracts import guidance,semantic_errors

needs_db=pytest.mark.skipif(not api_facts.DB.exists(),reason='installed reference database missing')
TRIPS='trips.mat contains table rec: fileName and box columns Kite, Hawk.'


def errs(code,problem='',prior='',text=''):
    return api_facts.errors(code,problem,prior,text)


@needs_db
def test_function_names_are_case_sensitive():
    found=errs('layer = fullyconnectedlayer(4);')
    assert any('case-sensitive' in e and 'fullyConnectedLayer' in e for e in found)
    assert errs('layer = fullyConnectedLayer(4);')==[]
    assert errs('x = nan(3); y = Inf; z = NaN(2);')==[]


@needs_db
def test_case_check_survives_unknown_workspace_only_for_camel_case_apis():
    assert any('case-sensitive' in e for e in errs('layer = fullyconnectedlayer(4);',prior='load("w.mat")'))


@needs_db
def test_table_columns_must_come_from_the_data():
    assert any('rec' in e and 'Wing' in e for e in errs('b = rec.Wing{2};',text=TRIPS))
    assert errs('b = rec.Kite{2};',text=TRIPS)==[]
    assert errs('n = rec.Properties.VariableNames;',text=TRIPS)==[]
    assert errs('rec.Owl = rec.Kite;',text=TRIPS)==[]
    prior='T = table([1;2],[3;4],VariableNames=["alpha","beta"]);'
    assert any('gamma' in e for e in errs('v = T.gamma;',prior=prior))
    assert errs('v = T.alpha;',prior=prior)==[]


@needs_db
def test_box_label_datastore_excludes_file_name_column():
    assert any('boxLabelDatastore' in e for e in errs('ds = boxLabelDatastore(rec);',text=TRIPS))
    assert errs('ds = boxLabelDatastore(rec(:,2:end));',text=TRIPS)==[]
    edited='load("trips.mat")\nfor k = 1:height(rec)\n    rec.fileName{k} = lower(rec.fileName{k});\nend'
    assert any('boxLabelDatastore' in e for e in errs('ds = boxLabelDatastore(rec);',prior=edited,text=TRIPS))
    assert any('Wing' in e for e in errs('b = rec.Wing{2};',prior=edited,text=TRIPS))


@needs_db
def test_table_type_guidance_does_not_forbid_columns():
    text=' '.join(api_facts.describe_types({'rec':'table'}))
    assert 'Other names are not members' not in text and 'column' in text


def test_class_name_lists_are_not_predictions():
    assert semantic_errors('classes = scores2label(s, categories(y));\npred = classes;','Evaluate the classifier.')
    assert semantic_errors('classNames = minibatchpredict(net, X);','Evaluate the classifier.')
    assert not semantic_errors('classes = scores2label(s, names);','Predict classes.')
    assert not semantic_errors('classes = categories(y);\npred = scores2label(s, classes);','Evaluate the classifier.')


def test_sort_permutation_is_the_second_output():
    assert semantic_errors('order = sort(lens);','Sort by length.')
    assert not semantic_errors('[lens, order] = sort(lens);','Sort by length.')
    assert not semantic_errors('idx = sort(randperm(9,3));','Pick three indices.')


def test_axes_text_is_set_with_label_functions():
    assert semantic_errors('set(gca,"Title","none");','Remove annotations.')
    assert semantic_errors('ax = gca;\nax.YLabel = "Hz";','Label the axis.')
    assert not semantic_errors('title("");\nylabel("Hz");','Label the axis.')
    assert not semantic_errors('cm = confusionchart(t,p);\ncm.Title = "Errors";','Show a confusion chart.')


def test_new_guidance_stays_generic():
    text='\n'.join(guidance('Read images from a datastore and detect boxes, then show activation channels'))
    assert 'readall' in text and 'boxLabelDatastore' in text and 'montage' in text
    assert not any(name in text for name in ('Ginny','Lucy','petGT','imageFilename'))
