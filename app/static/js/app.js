(function(){
 var sb=document.getElementById('sidebar'),sc=document.getElementById('scrim'),mb=document.getElementById('menuBtn');
 function t(o){sb.classList.toggle('open',o);sc.classList.toggle('open',o);}
 if(mb){mb.addEventListener('click',function(){t(!sb.classList.contains('open'));});sc.addEventListener('click',function(){t(false);});}
 document.querySelectorAll('[data-toggle-pw]').forEach(function(b){b.addEventListener('click',function(){
  var i=document.getElementById(b.dataset.togglePw);i.type=i.type==='password'?'text':'password';});});
 document.querySelectorAll('form[data-confirm]').forEach(function(f){f.addEventListener('submit',function(e){
  if(!confirm(f.dataset.confirm))e.preventDefault();});});
})();
