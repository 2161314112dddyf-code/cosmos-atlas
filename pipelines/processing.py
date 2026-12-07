"""All scientific cleaning, duplicate checks and aggregation execute in Spark."""
from __future__ import annotations

import hashlib
import json
import math
import os
import time
import uuid
from pathlib import Path

from pyspark.sql import SparkSession, Window, functions as F

from pipelines.common import DATA, REPORTS, ROOT, config, job, latest, read_json, write_json

GALAXY_MAP = dict(objname='object_name', objtype='object_type', ra='ra_deg', dec='dec_deg',
                 z='redshift', z_unc='redshift_error', z_tech='redshift_technique',
                 z_qual='redshift_unreliable', z_qual_flag='redshift_flag_updated', z_refcode='redshift_reference',
                 DistMpc='distance_mpc', DistMpc_unc='distance_error_mpc', DistMpc_method='distance_method',
                 ziDist='independent_distance_mpc', ziDist_unc='independent_distance_error_mpc',
                 Mstar='stellar_mass_msun', Mstar_unc='stellar_mass_error_msun',
                 SFR_hybrid='sfr_hybrid_msun_per_yr', SFR_hybrid_unc='sfr_hybrid_error',
                 SFR_W4='sfr_w4_msun_per_yr', SFR_W4_unc='sfr_w4_error',
                 ET_flag='sfr_caution_flag', Diam='angular_diameter_arcsec', Diam_qual='diameter_quality_flag')


def session():
    cfg = config()['spark']
    events = REPORTS / 'spark-events'
    events.mkdir(parents=True, exist_ok=True)
    builder = (SparkSession.builder.master(cfg['master']).appName('COSMOS-ATLAS')
            .config('spark.driver.memory', cfg['driver_memory'])
            .config('spark.sql.shuffle.partitions', str(cfg['shuffle_partitions']))
            .config('spark.sql.session.timeZone', 'UTC')
            .config('spark.eventLog.enabled', 'false' if os.name == 'nt' else 'true')
            .config('spark.eventLog.dir', events.as_uri())
            .config('spark.sql.adaptive.enabled', 'true')
            .config('spark.driver.bindAddress', '127.0.0.1')
            .config('spark.driver.host', '127.0.0.1'))
    if os.name == 'nt':
        # Hadoop's event writer invokes unavailable winutils chmod. A native Spark
        # listener retains real job/stage events using Java NIO and existing ACLs.
        import subprocess
        import pyspark
        source = ROOT / 'pipelines/java/LocalEventListener.java'
        build = ROOT / '.runtime/spark-listener'
        build.mkdir(parents=True, exist_ok=True)
        jar = build / ('listener-' + hashlib.sha256(source.read_bytes()).hexdigest()[:12] + '.jar')
        if not jar.exists():
            jdk = Path(os.environ['JAVA_HOME']) / 'bin'
            subprocess.run([str(jdk / 'javac.exe'), '-cp', str(Path(pyspark.__file__).parent / 'jars/*'), '-d', str(build), str(source)], check=True)
            subprocess.run([str(jdk / 'jar.exe'), '--create', '--file', str(jar), '-C', str(build), 'cosmos'], check=True)
        os.environ['COSMOS_SPARK_EVENTS'] = str(events / (uuid.uuid4().hex + '.jsonl'))
        builder = builder.config('spark.driver.extraClassPath', str(jar)).config('spark.extraListeners', 'cosmos.LocalEventListener')
    return builder.getOrCreate()


def truth(expr):
    return F.coalesce(expr, F.lit(False))


def galaxy_flags(df):
    for src, dest in GALAXY_MAP.items():
        if src in df.columns:
            df = df.withColumnRenamed(src, dest)
    if 'sfr_caution_flag' not in df.columns:
        df = df.withColumn('sfr_caution_flag', F.col('SFR_flag') if 'SFR_flag' in df.columns else F.lit(None).cast('boolean'))
    elif 'SFR_flag' in df.columns:
        if df.where(~F.col('sfr_caution_flag').eqNullSafe(F.col('SFR_flag'))).limit(1).count():
            raise ValueError('ET_flag and SFR_flag conflict; publishing forbidden')
    df = df.withColumn('ra_boundary_normalized', F.col('ra_deg') == 360)
    df = df.withColumn('ra_deg', F.when(F.col('ra_deg') == 360, 0.0).otherwise(F.col('ra_deg')))
    sky = F.col('ra_deg').between(0, 359.99999999999994) & F.col('dec_deg').between(-90, 90)
    rz = F.col('redshift').isNotNull() & (F.col('redshift_unreliable') == False)
    distance = (F.col('distance_mpc') > 0) & ((F.col('distance_method') == 'zIndependent') | ((F.col('distance_method') == 'Redshift') & (F.col('redshift_unreliable') == False)))
    mass = distance & (F.col('stellar_mass_msun') > 0) & (F.col('sfr_hybrid_msun_per_yr') > 0) & (F.col('sfr_caution_flag') == False)
    for name, expr in [('sky_eligible', sky), ('redshift_eligible', rz), ('distance_eligible', distance), ('mass_sfr_eligible', mass)]:
        df = df.withColumn(name, truth(expr))
    return (df.withColumn('object_id', F.sha2(F.concat(F.lit('ned:object:'), F.col('object_name')), 256))
            .withColumn('distance_kind', F.lit('catalog_luminosity_distance'))
            .withColumn('ra_sector', F.when(F.col('sky_eligible'), F.floor(F.col('ra_deg') / 30)).otherwise(-1)))


def origin(name):
    ref = F.lower(F.coalesce(F.col(name + '_reflink'), F.lit('')))
    return (F.when(ref.contains('calculated value'), 'calculated')
            .when(ref.rlike(r'href\s*=\s*[\x22\x27]?https?://(ui\.adsabs\.harvard\.edu|adsabs\.harvard\.edu|doi\.org|exoplanetarchive\.ipac\.caltech\.edu)/'), 'literature')
            .otherwise('unknown'))


def planet_flags(df):
    from pipelines.sources import PARAMETERS
    for p in PARAMETERS:
        for suffix, typ in [('_reflink', 'string'), ('lim', 'long'), ('err1', 'double'), ('err2', 'double')]:
            if p + suffix not in df.columns:
                df = df.withColumn(p + suffix, F.lit(None).cast(typ))
        df = df.withColumn(p + '_origin', origin(p))
    df = df.withColumn('radius_origin', F.col('pl_rade_origin')).withColumn('mass_origin', F.col('pl_bmasse_origin'))
    df = df.withColumn('mass_provenance', F.when(F.col('pl_bmassprov') == 'Mass', 'true_mass').when(F.col('pl_bmassprov') == 'Msini', 'msini').otherwise('unknown'))
    base = (F.col('pl_rade') > 0) & (F.col('pl_radelim') == 0) & (F.col('radius_origin') == 'literature')
    return (df.withColumn('planet_id', F.sha2(F.concat(F.lit('nea:planet:'), F.col('pl_name')), 256))
            .withColumn('system_id', F.when(F.col('hostname').isNotNull() & (F.col('hostname') != ''), F.sha2(F.concat(F.lit('nea:host:'), F.col('hostname')), 256)))
            .withColumnRenamed('ra', 'ra_deg').withColumnRenamed('dec', 'dec_deg')
            .withColumn('planet_radius_period_eligible', truth(base & (F.col('pl_orbper') > 0) & (F.col('pl_orbperlim') == 0)))
            .withColumn('planet_mass_radius_eligible', truth(base & (F.col('pl_bmasse') > 0) & (F.col('pl_bmasselim') == 0) & (F.col('mass_origin') == 'literature') & (F.col('mass_provenance') == 'true_mass'))))


def write_frame(df, path, partition=None):
    """Windows-safe bounded sink. Computation stays in Spark; no full-table collect.

    Stream one Spark partition at a time and write at most 50k rows per Arrow batch.
    This avoids requiring unofficial Hadoop winutils binaries on Windows.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq
    from pyspark.sql.pandas.types import to_arrow_schema
    path = Path(path)
    path.mkdir(parents=True, exist_ok=False)
    schema = to_arrow_schema(df.schema)
    buffers = {}
    sequences = {}
    def flush(key):
        rows = buffers[key]
        if not rows:
            return
        folder = path / f'{partition}={key}' if partition else path
        folder.mkdir(exist_ok=True)
        seq = sequences.get(key, 0)
        pq.write_table(pa.Table.from_pylist(rows, schema=schema), folder / f'part-{seq:05}.parquet', compression='snappy')
        sequences[key] = seq + 1
        buffers[key] = []
    # Repartition limits the maximum partition held by Spark's local iterator.
    for row in df.repartition(32).toLocalIterator(prefetchPartitions=False):
        record = row.asDict(recursive=True)
        key = record[partition] if partition else 0
        buffers.setdefault(key, []).append(record)
        if len(buffers[key]) >= 50000:
            flush(key)
    for key in buffers:
        flush(key)
    if not sequences:
        pq.write_table(pa.Table.from_pylist([], schema=schema), path / 'part-00000.parquet')


def transform(spark):
    cfg_hash = hashlib.sha256((ROOT / 'configs/project.yaml').read_bytes()).hexdigest()
    # Unique staging output; never overwrite a published immutable version.
    release = 'r-' + uuid.uuid4().hex[:16]
    result = dict(release_id=release, config_sha256=cfg_hash, datasets={}, quality={'datasets': []}, gold={})
    for source, dataset in [('ned_lvs', 'galaxies'), ('exoplanets', 'planets')]:
        with job(source, 'transforming') as j:
            m = latest(source)
            bronze = DATA / 'bronze' / source / m['snapshot_id']
            marker = read_json(bronze / '_manifest.json')
            # Explicit filenames avoid Hadoop's Windows directory enumeration,
            # which otherwise requires native winutils even for reads.
            df = spark.read.parquet(*[str(p) for p in sorted(bronze.glob('*.parquet'))])
            input_rows = df.count()
            key = 'objname' if dataset == 'galaxies' else 'pl_name'
            science = [n for n in df.columns if n not in ['source_file_sha256', 'source_row_index', 'source_snapshot_id', 'ingested_at', 'nul_padding_removed']]
            df = df.withColumn('_fingerprint', F.sha2(F.to_json(F.struct(*[F.col(n) for n in science]), options={'ignoreNullFields': 'false'}), 256))
            bad = df.where(F.col(key).isNull() | (F.col(key) == ''))
            structural = bad.count()
            if structural:
                write_frame(bad.withColumn('primary_reason', F.lit('empty_key')), DATA / 'quarantine' / dataset / release / 'structural')
            valid = df.where(F.col(key).isNotNull() & (F.col(key) != ''))
            ranked = valid.withColumn('_rank', F.row_number().over(Window.partitionBy('_fingerprint').orderBy('source_row_index')))
            duplicate = ranked.where('_rank > 1')
            duplicates = duplicate.count()
            if duplicates:
                write_frame(duplicate, DATA / 'lineage' / dataset / release / 'duplicates')
            unique = ranked.where('_rank = 1').drop('_rank')
            conflicts = unique.groupBy(key).count().where('count > 1').select(key)
            conflict_rows = unique.join(conflicts, key, 'inner')
            nconflicts = conflict_rows.count()
            if nconflicts:
                write_frame(conflict_rows.withColumn('primary_reason', F.lit('key_conflict')), DATA / 'quarantine' / dataset / release / 'conflicts')
                raise ValueError(f'{dataset}: {nconflicts} key conflicts; source cannot publish')
            clean = (galaxy_flags if dataset == 'galaxies' else planet_flags)(unique.drop('_fingerprint')).cache()
            n = clean.count()
            quality = dict(dataset=dataset, input_rows=input_rows, structural_rejected=structural,
                           duplicates_removed=duplicates, key_conflicts_quarantined=nconflicts, silver_rows=n,
                           row_conservation_passed=input_rows == structural + duplicates + nconflicts + n,
                           field_quality=[], eligibility_counts={})
            fields = (['ra_deg', 'dec_deg', 'redshift', 'distance_mpc', 'stellar_mass_msun', 'sfr_hybrid_msun_per_yr'] if dataset == 'galaxies'
                      else ['pl_rade', 'pl_orbper', 'pl_bmasse', 'pl_orbsmax', 'pl_orbeccen', 'sy_dist'])
            aggregations = []
            for field in fields:
                aggregations.append(F.sum(F.col(field).isNull().cast('long')).alias(field + '_missing'))
                invalid = (F.col(field) < -90) | (F.col(field) > 90) if field == 'dec_deg' else (F.col(field) < 0) | (F.col(field) >= 360) if field == 'ra_deg' else F.lit(False) if field == 'redshift' else F.col(field) <= 0
                if field == 'pl_orbeccen':
                    invalid = (F.col(field) < 0) | (F.col(field) > 1)
                aggregations.append(F.sum(truth(invalid).cast('long')).alias(field + '_invalid'))
                if field + 'lim' in clean.columns:
                    aggregations.extend([F.sum(truth(F.col(field + 'lim') != 0).cast('long')).alias(field + '_limits'), F.sum(F.col(field + 'lim').isNull().cast('long')).alias(field + '_unknown')])
            eligible = [c for c in clean.columns if c.endswith('_eligible')]
            aggregations += [F.sum(F.col(e).cast('long')).alias(e) for e in eligible]
            stats = clean.agg(*aggregations).first().asDict()
            for field in fields:
                quality['field_quality'].append(dict(field=field, missing_count=stats[field + '_missing'] or 0,
                                                     invalid_count=stats[field + '_invalid'] or 0,
                                                     limit_count=stats.get(field + '_limits', 0) or 0,
                                                     unknown_quality_count=stats.get(field + '_unknown', 0) or 0))
            quality['eligibility_counts'] = {e: stats[e] or 0 for e in eligible}
            out = DATA / 'silver' / dataset / release
            if dataset == 'galaxies':
                clean = clean.sortWithinPartitions('ra_deg')
            write_frame(clean, out, 'ra_sector' if dataset == 'galaxies' else None)
            clean.unpersist()
            m['silver_row_count'] = n
            result['datasets'][dataset] = dict(manifest=m, silver_path=out.relative_to(DATA).as_posix())
            result['quality']['datasets'].append(quality)
            j.update(processed_rows=n, expected_rows=input_rows, release_id=release)
    write_json(DATA / 'staging.json', result)
    write_json(REPORTS / 'quality' / f'{release}.json', result['quality'])
    return result


def aggregate(spark):
    state = read_json(DATA / 'staging.json')
    release = state['release_id']
    with job('pipeline', 'aggregating') as j:
        g = spark.read.option('basePath', str(DATA / state['datasets']['galaxies']['silver_path'])).parquet(*[str(p) for p in (DATA / state['datasets']['galaxies']['silver_path']).rglob('*.parquet')]).cache()
        p = spark.read.parquet(*[str(p) for p in (DATA / state['datasets']['planets']['silver_path']).glob('*.parquet')]).cache()
        def save(name, df):
            path = DATA / 'gold' / release / name
            write_frame(df, path)
            state['gold'][name] = path.relative_to(DATA).as_posix()
        sky = g.where("object_type = 'G' AND sky_eligible")
        for level, dims in config()['analysis']['sky_grids'].items():
            nr, nd = dims['n_ra'], dims['n_sin_dec']
            binned = sky.withColumn('ra_bin', F.least(F.lit(nr - 1), F.floor(F.col('ra_deg') / 360 * nr))).withColumn('dec_bin', F.least(F.lit(nd - 1), F.floor((F.sin(F.radians('dec_deg')) + 1) / 2 * nd)))
            save('sky_' + level, binned.groupBy('ra_bin', 'dec_bin').count())
        save('discoveries', p.groupBy('disc_year', 'discoverymethod').count())
        save('systems', p.where('system_id IS NOT NULL').groupBy('system_id', 'hostname').count())
        for field, eligibility in [('distance_mpc', 'distance_eligible'), ('redshift', 'redshift_eligible')]:
            values = g.where((F.col('object_type') == 'G') & F.col(eligibility))
            summary = values.agg(F.min(field).alias('minimum'), F.max(field).alias('maximum'), F.percentile_approx(field, 0.5, 10000).alias('median'), F.count('*').alias('count'))
            save(field + '_summary', summary)
            bounds = summary.first()
            if bounds['count']:
                lo, hi = bounds['minimum'], bounds['maximum']
                width = (hi - lo) / 40 if hi > lo else 1.0
                save(field + '_histogram', values.withColumn('bin', F.least(F.lit(39), F.floor((F.col(field) - lo) / width))).groupBy('bin').count().withColumn('minimum', F.lit(lo)).withColumn('width', F.lit(width)))
        save('mass_sfr_summary', g.where("object_type='G' AND mass_sfr_eligible").agg(F.count('*').alias('count'), F.min('stellar_mass_msun').alias('mass_min'), F.max('stellar_mass_msun').alias('mass_max'), F.min('sfr_hybrid_msun_per_yr').alias('sfr_min'), F.max('sfr_hybrid_msun_per_yr').alias('sfr_max')))
        state['overview'] = dict(ned_source_record_count=state['datasets']['galaxies']['manifest']['source_row_count'],
                                 default_galaxy_count=g.where("object_type='G'").count(), planet_count=p.count(),
                                 nonempty_host_count=p.where('system_id IS NOT NULL').select('hostname').distinct().count(),
                                 missing_host_count=p.where('system_id IS NULL').count(),
                                 galaxy_snapshot_id=state['datasets']['galaxies']['manifest']['snapshot_id'],
                                 planet_snapshot_id=state['datasets']['planets']['manifest']['snapshot_id'],
                                 default_galaxy_filter='object_type=G', last_successful_job_id=j.value['job_id'])
        state['gold_filters'] = {'object_type': 'G', 'quality_mode': 'reliable', 'sky': 'sky_eligible', 'histogram_bins': 40}
        g.unpersist()
        p.unpersist()
        j.update(release_id=release)
    write_json(DATA / 'staging.json', state)
    return state


def execute(command):
    started = time.monotonic()
    spark = session()
    try:
        if command == 'spark-smoke':
            result = {'sum_0_to_99': spark.range(100).groupBy().sum('id').first()[0], 'spark_version': spark.version}
            write_json(REPORTS / 'spark_smoke.json', result)
        else:
            result = (transform if command == 'transform' else aggregate)(spark)
    finally:
        spark.stop()
    result['elapsed_seconds'] = time.monotonic() - started
    return result
