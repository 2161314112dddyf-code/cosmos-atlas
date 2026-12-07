import pytest
import pyarrow as pa
import pyarrow.parquet as pq


@pytest.fixture(scope='module')
def spark():
    from pipelines.cli import setup_java
    from pipelines.processing import session
    setup_java()
    s=session()
    yield s
    s.stop()


def test_galaxy_quality_tristate_and_distance_methods(spark,tmp_path):
    from pipelines.processing import galaxy_flags
    base=dict(objname='A',objtype='G',ra=360.0,dec=90.0,z=-0.001,z_qual=False,z_qual_flag=True,
              DistMpc=5.0,DistMpc_method='Redshift',Mstar=10.0,SFR_hybrid=2.0,ET_flag=False)
    rows=[base,dict(base,objname='B',z_qual=True),dict(base,objname='C',z_qual=None),
          dict(base,objname='D',z_qual=True,DistMpc_method='zIndependent'),
          dict(base,objname='E',DistMpc=0.0),dict(base,objname='F',ET_flag=None),dict(base,objname='G',ra=361.0)]
    p=tmp_path/'g.parquet';pq.write_table(pa.Table.from_pylist(rows),p)
    result={r.object_name:r for r in galaxy_flags(spark.read.parquet(str(p))).collect()}
    assert result['A'].ra_deg==0 and result['A'].redshift<0 and result['A'].redshift_eligible
    assert result['A'].redshift_flag_updated is True and result['A'].mass_sfr_eligible
    assert not result['B'].distance_eligible and not result['C'].distance_eligible
    assert result['D'].distance_eligible and result['D'].mass_sfr_eligible
    assert result['E'].sky_eligible and not result['E'].distance_eligible
    assert result['F'].sfr_caution_flag is None and not result['F'].mass_sfr_eligible
    assert not result['G'].sky_eligible


def test_conflicting_sfr_alias_blocks(spark,tmp_path):
    from pipelines.processing import galaxy_flags
    p=tmp_path/'aliases.parquet'
    pq.write_table(pa.Table.from_pylist([{'ET_flag':True,'SFR_flag':False}]),p)
    with pytest.raises(ValueError,match='conflict'):
        galaxy_flags(spark.read.parquet(str(p)))


def test_planet_limits_origin_mass_provenance_and_empty_host(spark,tmp_path):
    from pipelines.processing import planet_flags
    paper='<a href="https://ui.adsabs.harvard.edu/abs/2023example">Paper</a>'
    base=dict(pl_name='A b',hostname='A',ra=10.0,dec=20.0,pl_rade=1.0,pl_radelim=0,pl_rade_reflink=paper,
              pl_bmasse=1.0,pl_bmasselim=0,pl_bmasse_reflink=paper,pl_bmassprov='Mass',pl_orbper=2.0,pl_orbperlim=0)
    rows=[base,dict(base,pl_name='B b',pl_bmassprov='Msini'),dict(base,pl_name='C b',pl_radelim=None),
          dict(base,pl_name='D b',pl_rade_reflink='Calculated Value'),dict(base,pl_name='E b',hostname=None),
          dict(base,pl_name='F b',pl_rade_reflink='Unknown'),dict(base,pl_name='G b',pl_radelim=1),
          dict(base,pl_name='H b',pl_rade_reflink='<a href=https://ui.adsabs.harvard.edu/abs/2023example target=ref>Paper</a>')]
    p=tmp_path/'p.parquet';pq.write_table(pa.Table.from_pylist(rows),p)
    result={r.pl_name:r for r in planet_flags(spark.read.parquet(str(p))).collect()}
    assert result['A b'].planet_radius_period_eligible and result['A b'].planet_mass_radius_eligible
    assert result['B b'].planet_radius_period_eligible and not result['B b'].planet_mass_radius_eligible
    assert not result['C b'].planet_radius_period_eligible
    assert result['D b'].radius_origin=='calculated' and not result['D b'].planet_mass_radius_eligible
    assert result['E b'].system_id is None
    assert not result['F b'].planet_radius_period_eligible and not result['G b'].planet_radius_period_eligible
    assert result['H b'].planet_radius_period_eligible
