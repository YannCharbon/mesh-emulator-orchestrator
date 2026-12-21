# SPDX-License-Identifier: Apache-2.0
#
# The guards shared by the test_*.sh scripts of this folder, sourced by them
# after HERE is set. Their messages name the calling script.

# The output directory <outdir> ($OUT): created, made absolute, refused if
# it is not empty (exit status 1).
test_outdir() {
	mkdir -p "$OUT" && OUT=$(realpath "$OUT")
	[ -z "$(ls -A "$OUT")" ] || { echo "$(basename "$0" .sh): $OUT is not empty" >&2; exit 1; }
}

# After the run: exit status 1 if its status ($RC) is not 0.
test_run_ok() {
	[ $RC = 0 ] || { echo "$(basename "$0" .sh): run failed ($OUT.run)"; exit 1; }
}
