#!/bin/bash
#SBATCH -o smilei-test-%j-%N.out
#SBATCH -J test_blas_vacuum_baseline
#SBATCH --mail-type=end
#SBATCH --nodes=1
#SBATCH --ntasks-per-node=1
# >>> HPC_CLUSTER_ENV
#SBATCH -A hpc1506181288
#SBATCH --partition=C032M0128G
#SBATCH --mail-user=2301110320@stu.pku.edu.cn
#SBATCH --qos=low

source /gpfs/share/software/module/init/profile.sh
module load anaconda/3.11 compiler/latest mpi/latest mkl/latest
export LD_LIBRARY_PATH=/gpfs/share/software/tools/anaconda/3.11/lib:/gpfs/share/home/2301110320/local/hdf5-intel/lib:${LD_LIBRARY_PATH}
export LIBRARY_PATH=/gpfs/share/software/tools/anaconda/3.11/lib:/gpfs/share/home/2301110320/local/hdf5-intel/lib:${LIBRARY_PATH}
export SIM_TOOLKIT_PARENT="/gpfs/share/home/2301110320/smilei/Toolkits/2D"
export SMILEI_BIN="/gpfs/share/home/2301110320/Smilei/smilei"
export SMILEI_TEST_BIN="/gpfs/share/home/2301110320/Smilei/smilei_test"
# <<< HPC_CLUSTER_ENV

if [[ -n "${SLURM_SUBMIT_DIR:-}" ]]; then
    SCRIPT_DIR="${SLURM_SUBMIT_DIR}"
else
    SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
fi
cd "${SCRIPT_DIR}"

unset I_MPI_FABRICS
export FI_PROVIDER=sockets
export I_MPI_FABRICS=ofi

echo "FI_PROVIDER=$FI_PROVIDER"
echo "I_MPI_FABRICS=$I_MPI_FABRICS"
echo "LD_LIBRARY_PATH=$LD_LIBRARY_PATH"

mpirun -np 1 "${SMILEI_TEST_BIN}" smilei_input.py
TEST_EXIT=$?
export SMILEI_TEST_EXIT_CODE=$TEST_EXIT
export PYTHONPATH="${SIM_TOOLKIT_PARENT}:${PYTHONPATH}"
python3 plot_case.py --preflight-only
exit $TEST_EXIT