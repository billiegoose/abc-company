  function [11:0] bars_color(input integer xx,yy);
    integer n;
    begin
      bars_color=0;
      if(xx<1920 && yy<1080) begin
        n=0;
        while(n<6 && xx >= (1920*(n+1)+3)/7) n=n+1;
        case(n)
          0:bars_color=12'hfff; 1:bars_color=12'hff0; 2:bars_color=12'h0ff;
          3:bars_color=12'h0f0; 4:bars_color=12'hf0f; 5:bars_color=12'hf00;
          6:bars_color=12'h00f;
        endcase
        if (((yy<5 || yy>=1075)&&(xx<30||xx>=1890)) ||
            ((xx<5 || xx>=1915)&&(yy<30||yy>=1050)) ||
            ((xx>=958&&xx<962)&&(yy<20||yy>=1060)) ||
            ((yy>=538&&yy<542)&&(xx<20||xx>=1900)) ||
            ((xx>=950&&xx<=970)&&(xx+540==yy+960||xx+yy==1500))) bars_color=0;
      end
    end
  endfunction
