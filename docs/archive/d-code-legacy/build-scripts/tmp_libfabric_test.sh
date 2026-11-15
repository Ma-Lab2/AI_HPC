#!/bin/bash
#SBATCH -o libfabric_test-%j.out
#SBATCH -J libfabric_test
#SBATCH -A hpc1506181288
#SBATCH --partition=C032M0128G
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --qos=low
#SBATCH --time=00:05:00

source /gpfs/share/software/module/init/profile.sh
module load anaconda/3.11 compiler/latest mpi/latest mkl/latest

echo "=== hostname ==="
hostname

echo "=== ldd smilei_test ==="
ldd /gpfs/share/home/2301110320/Smilei/smilei_test

echo "=== MPI lib path ==="
echo "LD_LIBRARY_PATH=$LD_LIBRARY_PATH"

echo "=== trying fi_info ==="
fi_info 2>&1 || echo "fi_info failed"

echo "=== trying simple run ==="
echo "I_MPI_FABRICS=shm FI_PROVIDER=sockets"
export I_MPI_FABRICS=shm
export FI_PROVIDER=sockets
echo "I_MPI_FABRICS=$I_MPI_FABRICS"
echo "FI_PROVIDER=$FI_PROVIDER"
/gpfs/share/home/2301110320/Smilei/smilei_test --version 2>&1 || echo "run failed"

echo "DONE"