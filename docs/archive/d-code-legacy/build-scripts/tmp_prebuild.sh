#!/bin/bash
set +e
echo "=== hdf5 parallel ==="
grep -E "Parallel HDF5|I/O filters" /gpfs/share/home/2301110320/local/hdf5-intel/lib/libhdf5.settings
echo "=== python headers ==="
module load anaconda/3.11
python -V
ls /gpfs/share/software/tools/anaconda/3.11/include/python* 2>/dev/null | head -5
python -c "import sysconfig; print(sysconfig.get_path('include'))"
echo "=== DONE ==="
