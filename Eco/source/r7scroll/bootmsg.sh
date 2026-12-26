printf '\n\033[1;36m---------------------------------------------\n'
printf '     RHODES ISLAND AUTHORIZATION PASS\n'
printf '%s\n' '---------------------------------------------'
printf '\033[0;37m\n'
boot_rows() {
    printf '%s\n' "$1"
    /bin/busybox usleep 50000
}
boot_rows '                      *
                     -.:@
                    :.-..*
                   :.:.:..%'
boot_rows '                 #..:   ...+
                %..:........#
               *..%@:=@+:%%. =
              *. -@@##@%%@@= .+'
boot_rows '             -.  =@@@@@@@@@+   :
            -... -%#+*#@@@%- .:.:
           -...   .%@@@@@%.   ...:@
          :.:.    :@@@@@@@-    ...:%'
boot_rows '        @:..     .#@@@@@@@%.     ...#
       #:...     -@%=%@@@#%-     ....+
      #....   ..-+-:-*@@@@@#-..    ...+
     +...    .=@#..@@@@@@@@@@@-.    ...='
boot_rows '    *.... .::-------------------::.. .:.=
   -...=..-=--+-.=::#:=.+-::-*-=*.-..=...:
  *.......................................-'
printf '\n\033[1;36m---------------------------------------------\n'
printf '\033[1;32mWelcome to Rhodes Island!\033[0m\n'
printf 'You are in Terminal /dev/tty0.\n'
printf 'Access Level: Operator\n'
printf 'LITTORAL OS  /  Eco 6.1  /  R7S\n'
unset -f boot_rows
