"""Exercise exact shell boundaries, angular orientation and the raster wire format."""

import math

import numpy as np
import pyarrow as pa

from backend.app.density import _accumulate


def test_density_conserves_boundary_objects_and_exclusions():
    sample = pa.record_batch({
        'ra_deg': [0., 359.99, 180., 90., 0., 0., 0., None],
        'dec_deg': [-90., 90., 0., 0., -90., -90., -90., None],
        'distance_mpc': [9.999, 10., 100., 300., 1000., None, 0., 1.],
        'sky_eligible': [True] * 7 + [False],
        'distance_eligible': [True] * 5 + [False, False, True],
    })
    result = _accumulate([sample], 'fixture')
    summary = result.summary
    assert (summary['galaxy_count'], summary['sky_count'], summary['sky_excluded_count']) == (8, 7, 1)
    assert summary['distance_eligible_count'] == 5
    assert math.isclose(summary['cell_area_deg2'] * 5000, 4 * math.pi * (180 / math.pi)**2)
    assert [row['total'] for row in summary['layers']] == [7, 1, 1, 1, 1, 1, 2]
    layers = {row['id']: row for row in summary['layers']}
    assert layers['d0']['counts'][0] == 1
    assert layers['d1']['counts'][-1] == 1
    assert layers['d2']['counts'][25 * 100 + 50] == 1
    assert layers['unqualified']['counts'][0] == 2
    for name, binary in result.raster.items():
        pixels = np.frombuffer(binary, '<u4').reshape(256, 512)
        assert int(pixels.sum()) == layers[name]['total']
    assert np.frombuffer(result.raster['d0'], '<u4')[0] == 1
    assert np.frombuffer(result.raster['d1'], '<u4')[-1] == 1
    assert np.frombuffer(result.raster['d2'], '<u4')[128 * 512 + 256] == 1
    wedge = summary['wedge']
    assert (wedge['total'], wedge['overflow_count'], wedge['distance_excluded_count']) == (4, 1, 2)
    assert wedge['counts'][1 * 100 + 99] == 1
    assert wedge['counts'][30 * 100 + 25] == 1
