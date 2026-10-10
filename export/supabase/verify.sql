-- Row counts after import; rows must equal expected.
select 'models' as object, count(*) as rows, 190 as expected from models union all
select 'price_snapshots' as object, count(*) as rows, 3633 as expected from price_snapshots union all
select 'field_sources' as object, count(*) as rows, 1508 as expected from field_sources union all
select 'v_models_analysis' as object, count(*) as rows, 180 as expected from v_models_analysis;
