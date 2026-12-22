module.exports = {
 content:['./app/templates/**/*.html'],
 darkMode:'class',
 safelist:[{pattern:/^(text|bg|border)-(emerald|amber|blue|green|red|slate|orange)-(50|400|500|600|700)$/}],
 theme:{extend:{colors:{primary:{50:'#eef3ff',100:'#dfe8ff',200:'#c1d3ff',300:'#9eb7ff',400:'#7395fb',500:'#4b72ee',600:'#3055d9',700:'#2041b8',800:'#1d3595',900:'#142562'}},fontFamily:{sans:['Inter','sans-serif'],display:['Inter','sans-serif']}}}
}
