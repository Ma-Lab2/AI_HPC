#!/bin/bash
#SBATCH -o libfabric_test2-%j.out
#SBATCH -J libfabric_test2
#SBATCH -A hpc1506181288
#SBATCH --partition=C032M0128G
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --qos=low
#SBATCH --time=00:05:00

source /gpfs/share/software/module/init/profile.sh
module load anaconda/3.11 compiler/latest mpi/latest mkl/latest

echo "=== trying LD_PRELOAD bypass ==="
export LD_LIBRARY_PATH=/gpfs/share/software/tools/anaconda/3.11/lib:/gpfs/share/home/2301110320/local/hdf5-intel/lib:${LD_LIBRARY_PATH}

# Check if libfabric is loaded via RPATH
echo "=== readelf RPATH ==="
readelf -d /gpfs/share/software/oneapi_hpc/2021.3/mpi/2021.3.0/lib/release/libmpi.so.12 2>/dev/null | grep -E 'RPATH|RUNPATH|NEEDED' | head -10

echo "=== try running with FI_LOG_LEVEL=debug ==="
export FI_LOG_LEVEL=debug
export FI_PROVIDER=tcp
export I_MPI_FABRICS=ofi
/gpfs/share/home/2301110320/Smilei/smilei_test --help 2>&1 | head -20 || echo "crashed"

echo "DONE"