module.exports = {
 content:['./app/templates/**/*.html'],
 darkMode:'class',
 safelist:[{pattern:/^(text|bg|border)-(emerald|amber|blue|green|red|slate|orange)-(50|400|500|600|700)$/}],
 theme:{extend:{colors:{primary:{50:'#ecf8f4',100:'#d3f1e7',200:'#aee0d3',300:'#7bc6b6',400:'#3aa392',500:'#188376',600:'#00675b',700:'#005349',800:'#103e39',900:'#092c28'}},fontFamily:{sans:['Inter','sans-serif'],display:['Inter','sans-serif']}}}
}
