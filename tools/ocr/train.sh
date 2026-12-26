#!/bin/bash
# Trains the Sanskrit reading model further from Tesseract's own Devanagari model (Apache 2.0) and packs it for the site.
# Run in the work folder of make_lines.py, with tesseract-ocr 5 and Devanagari.traineddata of tessdata_best in $TESSDATA.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); TESSDATA=${TESSDATA:-$HOME/tessdata}; BASE=$TESSDATA/Devanagari.traineddata
CONFIG=${CONFIG:-/usr/share/tesseract-ocr/5/tessdata/configs/lstm.train}
case "$1" in
  lines)    # train.sh lines FIRST LAST : 400 practice lines for each number
    mkdir -p gen lf; [ -f dv.lstm-unicharset ] || combine_tessdata -u "$BASE" dv.
    for i in $(seq "$2" "$3"); do n=$(printf %03d "$i"); [ -f "lf/s$n.lstmf" ] && continue
      python3 "$HERE/make_lines.py" $((1000 + i)) 400 "gen/s$n"
      OMP_THREAD_LIMIT=1 tesseract "gen/s$n.tif" "lf/s$n" --tessdata-dir "$TESSDATA" -l Devanagari --psm 13 "$CONFIG"; rm "gen/s$n.tif"; done ;;
  learn)    # train.sh learn NAME ITERATIONS RATE [CHECKPOINT]
    mkdir -p ck; ls "$PWD"/lf/s*.lstmf | shuf --random-source=<(yes) > train.list; [ -f base.lstm ] || combine_tessdata -e "$BASE" base.lstm
    lstmtraining --continue_from "${5:-base.lstm}" --traineddata "$BASE" --model_output "ck/$2" --train_listfile train.list --max_iterations "$3" --learning_rate "$4" ;;
  pack)     # train.sh pack CHECKPOINT words.txt : ck -> anv.traineddata.gz, whole numbers instead of decimals, our own word list
    rm -rf pack; mkdir pack; lstmtraining --stop_training --convert_to_int --continue_from "$2" --traineddata "$BASE" --model_output pack/m.traineddata
    cp "$3" pack/w.txt; cd pack; combine_tessdata -u m.traineddata anv.; rm anv.lstm-word-dawg; wordlist2dawg w.txt anv.lstm-word-dawg anv.lstm-unicharset
    combine_tessdata anv.; gzip -9 -n -c anv.traineddata > ../anv.traineddata.gz; ls -l ../anv.traineddata.gz ;;
  *) echo "train.sh lines|learn|pack"; exit 1 ;;
esac
