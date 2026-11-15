#!/bin/bash
#SBATCH -J smilei_build_anaconda_mpi
#SBATCH -A hpc1506181288
#SBATCH --partition=C032M0128G
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=16
#SBATCH --qos=low
#SBATCH --time=02:00:00
#SBATCH -o /gpfs/share/home/2301110320/Smilei/smilei_build_anaconda_mpi_%j.out
#SBATCH -e /gpfs/share/home/2301110320/Smilei/smilei_build_anaconda_mpi_%j.err

set -euo pipefail
export LANG=C
export LC_ALL=C
export LC_CTYPE=C

echo "START $(date -u +%Y-%m-%dT%H:%M:%SZ)"
source /gpfs/share/software/module/init/profile.sh
module load compiler/latest mpi/latest mkl/latest anaconda/3.11

echo "=== mpirun:"
which mpirun
echo "=== mpiicpc:"
which mpiicpc
echo "=== python:"
which python
python -V

export SMILEICXX=mpiicpc
export HDF5_ROOT_DIR=$HOME/local/hdf5-intel
export PYTHONEXE=python
export LD_LIBRARY_PATH=$HDF5_ROOT_DIR/lib:${LD_LIBRARY_PATH:-}
export LIBRARY_PATH=$HDF5_ROOT_DIR/lib:${LIBRARY_PATH:-}

cd $HOME/Smilei
echo "HDF5_ROOT_DIR=$HDF5_ROOT_DIR"
make clean || true
make -j 16 machine=haswell_intel 2>&1 | tee build_wmsk1_anaconda_mpi.log
ls -la smilei smilei_test
file smilei smilei_test
echo "DONE $(date -u +%Y-%m-%dT%H:%M:%SZ)"