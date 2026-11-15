#!/bin/bash
#SBATCH -o debug_test-%j.out
#SBATCH -J debug_test
#SBATCH -A hpc1506181288
#SBATCH --partition=C032M0128G
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --qos=low
#SBATCH --time=00:05:00

source /gpfs/share/software/module/init/profile.sh
module load anaconda/3.11 compiler/latest mpi/latest mkl/latest

export LD_LIBRARY_PATH=/gpfs/share/software/tools/anaconda/3.11/lib:/gpfs/share/home/2301110320/local/hdf5-intel/lib:${LD_LIBRARY_PATH}

echo "=== I_MPI_DEBUG=5 ==="
export I_MPI_DEBUG=5
export I_MPI_FABRICS=shm
/gpfs/share/home/2301110320/Smilei/smilei_test --help 2>&1 || echo "FAILED"

echo "DONE"